"""Integration boundaries with the game, network and desktop replaced by fixtures."""
import json
from pathlib import Path
import queue
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import electron_bridge as bridge
from relic_prices import RelicPriceCache
from relic_scanner import DEFAULT_ROI, RewardMatch
from tests.relics.test_relic_opening import reward_frame


class RelicBridgeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.events = []
        self.stub('log_folder', return_value=self.root/'logs')
        self.stub('send', side_effect=self.events.append)
        self.log = self.stub('log_event')
        self.stub('platform.system', return_value='Windows')
        self.ocr = self.stub('verify_ocr_runtime')
        self.catalog = [{'id':'fixture', 'slug':'lex_prime_blueprint',
                         'i18n':{'en':{'name':'Lex Prime Blueprint'}}}]

    def stub(self, name, **kwargs):
        p = patch('electron_bridge.'+name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def engine(self):
        engine = bridge.Engine.__new__(bridge.Engine)
        engine.lock = threading.RLock()
        engine._catalog_refresh_lock = threading.Lock()
        engine._catalog_stamp = None
        engine.stopping = threading.Event()
        engine.relic_events = queue.Queue()
        engine._init_relic_settings()
        engine.relic_roi = DEFAULT_ROI
        engine.catalog, engine.market_by_slug, engine.orders = [], {}, []
        engine.relic_prices = Mock()
        engine.relic_prices.snapshot.return_value = {'sell':17, 'status':'fresh'}
        engine.relic_prices.recent.return_value = []
        engine._bind_catalog = Mock()
        engine.inventory = Mock(return_value={})
        self.addCleanup(engine._stop_relic_monitor)
        return engine

    def test_cold_then_cached_and_fresh_catalog_restart_explicit_off(self):
        monitor = self.stub('RelicAutoMonitor')
        engine = self.engine()
        self.assertFalse(engine._relic_status()['enabled'])
        waiting = engine.relic_auto({'enabled':True})
        self.assertEqual(waiting['state'],'waiting_catalog')
        monitor.assert_not_called()
        (self.root/'market_items.json').write_text(json.dumps(self.catalog))
        with patch.object(bridge,'CACHE_DIR',self.root), patch.object(bridge,'load_catalog',return_value=self.catalog):
            engine._warm_public_cache('wfm')
            engine._reconcile_relic_auto()
        self.assertTrue(engine._relic_status()['running'])
        monitor.return_value.start.assert_called_once()
        engine._stop_relic_monitor()
        new = self.engine()
        self.assertEqual(new._relic_status()['state'],'waiting_catalog')
        new.catalog = self.catalog
        new._reconcile_relic_auto()
        self.assertEqual(monitor.return_value.start.call_count,2)
        new.relic_auto({'enabled':False})
        self.assertFalse(self.engine()._relic_status()['enabled'])

    def test_failed_catalog_and_missing_language_have_distinct_status(self):
        engine = self.engine()
        engine.relic_auto({'enabled':True})
        with patch.object(bridge,'CACHE_DIR',self.root), patch.object(bridge,'load_catalog',side_effect=OSError):
            engine._warm_public_cache('wfm')
        self.assertEqual(engine._relic_status()['state'],'catalog_error')
        engine.catalog = self.catalog
        self.ocr.side_effect = RuntimeError('Не найдена модель rus.traineddata')
        engine._reconcile_relic_auto()
        self.assertIn('rus.traineddata',engine._relic_status()['error'])
        self.assertFalse(engine._relic_status()['running'])

    def test_manual_capture_pending_partial_close_and_outdated_callbacks(self):
        engine = self.engine()
        engine.catalog = self.catalog
        frame, _ = reward_frame(count=3)
        source = engine._manual_monitor = engine._new_relic_monitor()
        source.foreground = lambda: True
        source.capture = lambda: frame
        source.scene_guard = lambda image: False
        source.recognize = lambda *_: [
            RewardMatch('Player123','Лекс Прайм','lex_prime_blueprint',ducats=15),
            RewardMatch('Player456',problem='Не распознано'),
            RewardMatch('','Чертёж Формы',problem='Нет рынка')]
        self.stub('is_warframe_foreground',return_value=True)
        result = engine.relic_scan({})
        self.assertNotIn('matches',result)
        start = engine.relic_events.get(timeout=1)
        detected = engine.relic_events.get(timeout=1)
        engine._relay_relic_event(*start)
        self.assertTrue(self.events[-1]['value']['pending'])
        self.assertFalse(self.events[-1]['value']['ocr_error'])
        engine._relay_relic_event(*detected)
        value = self.events[-1]['value']
        self.assertEqual(value['phase'],'partial')
        self.assertEqual(len(value['geometry']['slots']),3)
        self.assertEqual(value['matches'][0]['market']['sell'],17)
        self.assertEqual(value['matches'][2]['slot'],2)
        self.assertTrue(value['matches'][2]['nonmarket'])
        engine.relic_prices.schedule.assert_called_once_with(['lex_prime_blueprint'],urgent=True)
        engine._on_relic_price('lex_prime_blueprint',{'sell':12})
        self.assertEqual(self.events[-1]['value']['opening_id'],result['opening_id'])
        source._close_reward('fixture_done')
        engine._relay_relic_event(*engine.relic_events.get(timeout=1))
        self.assertEqual(self.events[-1]['event'],'relic_closed')
        engine._relay_relic_event(*detected)
        self.assertEqual(self.events[-1]['event'],'relic_closed')
        engine._on_relic_price('lex_prime_blueprint',{'sell':14})
        self.assertIsNone(self.events[-1]['value']['opening_id'])
        engine.relic_auto({'enabled':False})
        engine._relay_relic_event(*start)
        self.assertEqual(self.events[-1]['event'],'relic_auto_status')
        self.assertNotIn('Player',str(self.events)+str(self.log.mock_calls))

    def test_offline_quote_reports_unavailable_without_retry_spam(self):
        updates = queue.Queue()
        fetch = Mock(side_effect=OSError('offline'))
        cache = RelicPriceCache(path=self.root/'prices.json',fetcher=fetch,
                                on_update=lambda key,row:updates.put(row))
        self.addCleanup(cache.stop)
        cache.schedule(['lex_prime_blueprint'],urgent=True)
        row = updates.get(timeout=2)
        self.assertEqual(row['status'],'unavailable')
        self.assertIsNone(row['sell'])
        cache.schedule(['lex_prime_blueprint'],urgent=True)
        cache.stop()
        fetch.assert_called_once()
