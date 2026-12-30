"""Offline OCR → planner IPC with the real session file and no desktop."""
import queue
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from core import Item
from electron_bridge import Engine
from features.sessions_events.book import SessionBook
from inventory_prices import InventoryPriceCache
from market_catalog import MarketCatalog
from relic_scanner import RewardMatch
from trade_analytics import CostBasis
from trade_center import TradeJournal


class JournalIPC(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        e = self.engine = Engine.__new__(Engine)
        e.sessions = SessionBook(root/'sessions.json', TradeJournal(root/'journal.json'),
                                 CostBasis(root/'costs.json'))
        e.lock, e._relic_lock = threading.RLock(), threading.RLock()
        e.relic_events, e.stopping = queue.Queue(), threading.Event()
        e._new_relic_monitor()
        e.market_by_slug = {s: {'slug': s, 'id': s, 'i18n': {'ru': {'name': ru}, 'en': {'name': en}}}
                            for s, ru, en in [('lex', 'Лекс Прайм', 'Lex Prime'),
                                              ('frost', 'Фрост Прайм', 'Frost Prime')]}
        e.catalog, e.metadata = list(e.market_by_slug.values()), {}
        e.market_catalog = MarketCatalog(e)
        e.items = [Item('1', '', '', 1, name='Оксий', name_en='Oxium', name_ru='Оксий')]
        e.price_cache = InventoryPriceCache(root/'prices.json')
        e.relic_prices = Mock()
        e.relic_prices.snapshot.side_effect = lambda slug: {
            'status': 'fresh', 'sell': {'lex': 5, 'frost': 32}.get(slug), 'checked': time.time()}
        for name in ('electron_bridge.send', 'electron_bridge.log_event', 'core.request_json'):
            stub = patch(name)
            self.addCleanup(stub.stop)
            self.http = stub.start()
        self.sid = self.call('start')['current']['id']

    def call(self, action, **args):
        return self.engine.dispatch('sessions_events', dict(action=action, **args))

    def test_session_switch_while_ocr_start_waits_in_queue(self):
        e = self.engine
        event = dict(opening_id='delayed', origin='screen')
        e._relic_source.put(('relic_auto_started', event))
        self.call('finish', id=self.sid)
        self.call('start')
        result = dict(event, matches=[RewardMatch('secret', 'Lex Prime', 'lex')], phase='partial')
        e._relic_source.put(('relic_auto_detected', result))
        e._relay_relic_event(*e.relic_events.get_nowait())
        e._relay_relic_event(*e.relic_events.get_nowait())
        session = self.call('journal')['current']
        self.assertEqual(session['pending_count'], 0)
        e.relic_prices.schedule.assert_called_once_with(['lex'], urgent=True)

    def test_scanner_proposal_then_one_explicit_selection(self):
        e = self.engine
        event = dict(opening_id='abc123', origin='screen')
        e._relic_source.put(('relic_auto_started', event))
        e._relay_relic_event(*e.relic_events.get_nowait())
        matches = [RewardMatch('secret', 'Lex Prime', 'lex'), RewardMatch('secret'),
                   RewardMatch('secret', 'Frost Prime', 'frost')]
        e._relic_source.put(('relic_auto_detected', dict(event, matches=matches, phase='partial')))
        e._relay_relic_event(*e.relic_events.get_nowait())
        session = self.call('journal')['current']
        self.assertEqual((session['pending_count'], session['reward_count']), (1, 0))
        self.assertNotIn('pending', session)
        pending = self.call('journal_page', id=self.sid, offset=0, pending_offset=0)
        self.assertEqual(pending['rewards'], [])
        self.assertNotIn('secret', str(pending))
        self.assertEqual(pending['pending'][0]['slots'][2]['name'], 'Фрост Прайм')
        e.relic_prices.snapshot.side_effect = lambda slug: {'status': 'stale'}
        self.call('confirm', id=self.sid, event_id='abc123', own=0, selected=2, method='Разрывы',
                  refinement='Radiant', rarity='common', selected_rarity='rare')
        session = self.call('journal')['current']
        self.assertEqual(session['reward_count'], 1)
        self.assertEqual(session['stats']['ally_gain'], 27)
        self.assertEqual(session['stats']['potential'], 32)
        self.assertEqual(session['stats']['luck']['rare'], 0)
        self.assertAlmostEqual(session['stats']['luck']['expected'], .1)
        e.relic_prices.schedule.assert_called_once_with(['frost', 'lex'], urgent=True)
        self.http.assert_not_called()

    def test_offline_bilingual_search_stale_and_unknown(self):
        with patch('market_catalog.load_detail_cache', return_value={}):
            self.assertEqual(self.call('loot_search', query='oxiu')[0]['name'], 'Оксий')
            self.assertEqual(self.call('loot_search', query='frost')[0]['name'], 'Фрост Прайм')
        self.engine.relic_prices.snapshot.side_effect = lambda slug: {
            'status': 'stale', 'sell': 99, 'checked': time.time()-9999}
        self.call('manual', id=self.sid, event_id='manual-1', method='Защита', item='Lex Prime', quantity=2, rarity='uncommon')
        session = self.call('journal')['current']
        self.assertIsNone(session['stats']['potential'])
        self.assertEqual(session['stats']['known'], 2)
        self.assertEqual(session['stats']['luck']['sample'], 0)
        page = self.call('journal_page', id=self.sid, offset=0, pending_offset=0)
        self.assertEqual(page['rewards'][0]['slots'][0]['name'], 'Лекс Прайм')
        self.engine.relic_prices.schedule.assert_not_called()
        self.http.assert_not_called()
