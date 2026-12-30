"""Offline-only catalog lifecycle and guide projection contracts."""
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

import core
import electron_bridge as bridge
import item_database
import item_metadata
from core import Item


class CatalogLifecycleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / 'market_items.json'
        self.marker = self.root / 'market_items.schema2'
        with patch.object(bridge, 'load_last_snapshot', return_value=None), patch('electron_bridge.threading.Thread'):
            self.engine = bridge.Engine()
        self.engine.relic_prices = Mock()
        self.engine.inventory = Mock(return_value={})
        self.addCleanup(self.engine.pool.shutdown)
        self.events = []
        self.rows = [{'id':'a', 'slug':'baton', 'i18n':{'en':{'name':'Baton'},'ru':{'name':'Жезл'}}}]
        for mock in (patch.object(bridge, 'CACHE_DIR', self.root),
                     patch.object(bridge, 'send', side_effect=self.events.append)):
            mock.start()
            self.addCleanup(mock.stop)

    def store(self, age=0, marker=True):
        self.file.write_text(json.dumps(self.rows), encoding='utf8')
        when = time.time() - age
        os.utime(self.file, (when, when))
        if marker:
            self.marker.write_text('2')

    def test_warm_and_next_sync_reuse_decoded_catalog_and_matcher(self):
        self.store()
        with patch.object(core.json, 'load', wraps=json.load) as decode, \
             patch.object(bridge, 'catalog_index', wraps=bridge.catalog_index) as index, \
             patch.object(core, 'request_json') as fetch:
            self.engine._warm_public_cache('wfm')
            installed = self.engine.catalog
            self.engine.sync_catalog({})
            self.assertIs(self.engine.catalog, installed)
            self.assertIs(self.engine.market_by_id['a'], installed[0])
            self.assertIs(self.engine.market_by_slug['baton'], installed[0])
        self.assertEqual((decode.call_count, index.call_count, fetch.call_count), (1, 1, 0))

    def test_stale_is_ready_before_fetch_and_changed_language_rebuilds(self):
        self.store(age=core.CATALOG_TTL+100)
        fresh = [{**self.rows[0], 'i18n':{'en':{'name':'Baton'},'ru':{'name':'Посох'}}}]
        def fetch(_):
            self.assertTrue(any(x['event']=='relic_catalog_ready' for x in self.events))
            self.assertEqual(self.engine.market_by_id['a']['i18n']['ru']['name'], 'Жезл')
            return {'data':fresh}
        with patch.object(core, 'request_json', side_effect=fetch) as network, \
             patch.object(bridge, 'catalog_index', wraps=bridge.catalog_index) as index:
            self.engine._warm_public_cache('wfm')
        self.assertEqual((network.call_count, index.call_count), (1, 2))
        self.assertEqual(self.engine.market_by_id['a']['i18n']['ru']['name'], 'Посох')

    def test_legacy_offline_then_online_same_rows_reuses_index_and_upgrades_marker(self):
        self.store(marker=False)
        with patch.object(core, 'request_json', side_effect=[OSError('offline'), {'data':self.rows}]) as network, \
             patch.object(bridge, 'catalog_index', wraps=bridge.catalog_index) as index:
            self.engine._warm_public_cache('wfm')
            self.assertFalse(self.marker.exists())
            self.engine.sync_catalog({})
        self.assertTrue(self.marker.exists())
        self.assertEqual((network.call_count, index.call_count), (2,1))

    def test_cold_concurrent_sync_single_fetch_and_single_install(self):
        entered, release = threading.Event(), threading.Event()
        def fetch(_):
            entered.set()
            self.assertTrue(release.wait(2))
            return {'data':self.rows}
        with patch.object(core,'request_json',side_effect=fetch) as network, \
             patch.object(bridge,'catalog_index',wraps=bridge.catalog_index) as index, ThreadPoolExecutor(2) as pool:
            warm = pool.submit(self.engine._warm_public_cache, 'wfm')
            self.assertTrue(entered.wait(2))
            sync = pool.submit(self.engine.sync_catalog, {})
            release.set()
            warm.result(timeout=3)
            sync.result(timeout=3)
        self.assertEqual((network.call_count,index.call_count), (1,1))
        self.assertEqual(json.loads(self.file.read_text(encoding='utf-8')), self.rows)

    def test_invalid_fresh_disk_and_failed_network_do_not_enable_catalog(self):
        self.store()
        self.file.write_text('[{"id":true,"slug":"bad"}]')
        with patch.object(core,'request_json',side_effect=OSError('offline')) as network:
            self.engine._warm_public_cache('wfm')
        self.assertTrue(self.engine._catalog_failed)
        self.assertFalse(self.engine.catalog)
        self.assertEqual(network.call_count, 1)

    def test_empty_inventory_skips_metadata_until_first_items_are_bound(self):
        with patch.object(bridge.threading,'Thread') as thread:
            self.engine.start_public_cache()
            self.assertEqual([x.kwargs['args'] for x in thread.call_args_list], [('wfm',)])
            self.engine.items = [Item(key='a', source='Mods',game_ref='/Lotus/A',quantity=1)]
            self.engine._bind_catalog()
            self.engine._bind_catalog()
            self.assertEqual([x.kwargs['args'] for x in thread.call_args_list], [('wfm',), ('wfcd',)])

    def test_both_wfcd_consumers_share_raw_source_limit(self):
        lock = threading.Lock()
        active = peak = 0
        class Response(io.BytesIO):
            def read(response, size):
                nonlocal active, peak
                with lock:
                    active += 1
                    peak = max(peak, active)
                time.sleep(.025)
                with lock:
                    active -= 1
                return super().read(size)
        def source(*args, **kwargs):
            return Response(b'[{"uniqueName":"/Lotus/A","name":"A"}]')
        with patch.object(item_database,'urlopen',side_effect=source), patch.object(item_metadata,'urlopen',side_effect=source), ThreadPoolExecutor(6) as pool:
            tasks = [pool.submit(item_database._read_category, c, self.root/'guide') for c in ('Primary','Melee','Warframes')]
            tasks += [pool.submit(item_metadata._read_data, c, directory=self.root/'meta', refresh=False) for c in ('Primary','Melee','Warframes')]
            for task in tasks:
                self.assertTrue(task.result())
        self.assertEqual(peak, 2)

    def test_guide_revision_reflects_localization_links_and_status_not_personal_fields(self):
        rows = [{'ref':'/Lotus/A','category':'Primary','name':'Baton','tradable':True,'xp':42,'owned':True}]
        self.engine.catalog = self.rows
        args = {'guide_only':True,'local_only':True}
        with patch.object(item_database, 'load_database',return_value=(rows,[])), \
             patch('mod_localization.load_mod_russian',return_value={}) as locale, \
             patch.object(item_database, 'with_progress',side_effect=AssertionError('private progress')):
            first=self.engine.item_database(args)
            self.assertIn('market',first['items'][0])
            # Cold guide now borrows the exact WFM Russian name.
            self.assertEqual(first['items'][0]['name_ru'],'Жезл')
            self.assertNotIn('owned',first['items'][0])
            self.assertNotIn('xp',first['items'][0])
            args.update(local_only=False,known_revision=first['revision'])
            second=self.engine.item_database(args)
            self.assertTrue(second['unchanged'])
            self.assertNotIn('items',second)
            with patch.object(item_database, 'load_database',return_value=(rows,['Melee'])):
                fallback=self.engine.item_database(args)
                self.assertTrue(fallback['unchanged'])
                self.assertEqual(fallback['failed'],['Melee'])
                self.assertTrue(locale.call_args.kwargs['cache_only'])
            locale.return_value={'/lotus/a':{'name_ru':'Жезл'}}
            same_label=self.engine.item_database(args)
            self.assertTrue(same_label['unchanged'])
            self.assertNotIn('items',same_label)
            self.assertEqual(first['revision'],same_label['revision'])
            # Revision tracks public values, not the source of an identical label.
            locale.return_value={'/lotus/a':{'name_ru':'Посох'}}
            third=self.engine.item_database(args)
            self.assertEqual(third['items'][0]['name_ru'],'Посох')
            self.assertNotEqual(first['revision'],third['revision'])
            self.engine.catalog=[]
            args.update(known_revision=third['revision'])
            fourth=self.engine.item_database(args)
            self.assertEqual(fourth['items'][0]['market'],'')
            self.assertNotEqual(third['revision'],fourth['revision'])
