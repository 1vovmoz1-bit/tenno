"""Focused regression for background public-data hydration (no WFM writes)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from core import Item
from electron_bridge import Engine


class PublicCacheTests(unittest.TestCase):
    def setUp(self):
        with patch('electron_bridge.load_last_snapshot', return_value=None), \
             patch('electron_bridge.threading.Thread'), patch('electron_bridge.TradeJournal'), \
             patch('electron_bridge.CostBasis'):
            self.engine = Engine()
        self.engine.items = [Item(key='one', source='Mods', game_ref='/Lotus/X',
                                  quantity=1, name='Test', slug='test')]

    def tearDown(self):
        self.engine.stopping.set()
        self.engine.pool.shutdown(wait=False, cancel_futures=True)

    def test_refresh_runs_once_per_public_source(self):
        with patch('electron_bridge.threading.Thread') as thread:
            self.engine.start_public_cache()
            self.engine.start_public_cache()
        self.assertEqual(thread.call_count, 2)
        sources = [c.kwargs['args'][0] for c in thread.call_args_list]
        self.assertEqual(sources, ['wfm', 'wfcd'])

    def test_wfm_refresh_adds_live_catalog_and_emits_event(self):
        catalog = [{'id': '123', 'slug': 'example', 'gameRef': '/Lotus/X'}]
        with patch('electron_bridge.load_catalog', return_value=catalog), patch('electron_bridge.send') as send:
            self.engine._warm_public_cache('wfm')
        self.assertEqual(self.engine.catalog, catalog)
        self.assertEqual(send.call_args.args[0]['event'], 'public_cache')

    def test_cached_catalog_survives_offline_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'market_items.json').write_text(json.dumps([{'id':'a','slug':'b'}]))
            with patch('electron_bridge.CACHE_DIR', root), \
                 patch('electron_bridge.load_catalog', side_effect=OSError('offline')), \
                 patch('electron_bridge.send') as send:
                self.engine._warm_public_cache('wfm')
            self.assertEqual(len(self.engine.catalog), 1)
            self.assertEqual(send.call_args.args[0]['event'], 'public_cache')

    def test_wfcd_refresh_enriches_local_item(self):
        metadata = {'/lotus/x': {'name': 'Test', 'imageName': 'test.png', 'category': 'Mods'}}
        with patch('electron_bridge.resolve_metadata', return_value=(metadata, [])), \
             patch('electron_bridge.send') as send:
            self.engine._warm_public_cache('wfcd')
        self.assertEqual(self.engine.metadata, metadata)
        changed = send.call_args.args[0]['value']['inventory']
        self.assertTrue(changed['invalidated'])
        self.assertNotIn('items', changed)  # hydration signals a fresh bounded query
        self.assertEqual(self.engine.dispatch('inventory', {})['items'][0]['image'], 'test.png')


if __name__ == '__main__':unittest.main()
