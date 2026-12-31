"""Read-only terminal integration with offline WFM fixtures."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import core
from market_catalog import MarketCatalog
from market_history import MarketHistory
from order_market import PublicOrderMarket
from tests.market.test_market_catalog import offer


class MarketHistoryTests(unittest.TestCase):
    def setUp(self):
        self.loader = Mock(return_value={'data': [
            offer('sell', 1, 'me'), offer('sell', 2, 'away', status='offline'),
            offer('sell', 7, 'active', perTrade=3), offer('buy', 8, 'away', status='offline')]})
        self.engine = SimpleNamespace(lock=threading.Lock(), trade=SimpleNamespace(username='me'),
                                      public_order_market=PublicOrderMarket(loader=self.loader))
        self.catalog = MarketCatalog(self.engine)
        self.item = dict(item_id='part', slug='part', name='Деталь', stale=False, subtypes=[], subtype=None)
        for key in ('rank', 'charges', 'amber_stars', 'cyan_stars'):
            self.item[key] = self.item['max_' + key] = None
        self.catalog.resolve = Mock(return_value=self.item)
        self.adapter = MarketHistory(self.catalog)
        self.args = {'item_id': 'part'}
        # WFM daily buckets are dates, not a just-sampled wall clock. On Windows
        # datetime.now() can be ahead of time.time() at microsecond precision,
        # causing the correct future-row guard to reject a same-instant fixture.
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday = today - timedelta(days=1)
        row = dict(datetime=yesterday.isoformat(), median=16, volume=5)
        future = dict(datetime=(today + timedelta(days=2)).isoformat(), median=99, volume=999)
        self.payload = {'payload': {'statistics_closed': {'90days': [row, future]}}}

    @patch('market_analysis.request_json')
    def test_terminal_book_cache_shared_and_history_lazy(self, request):
        request.return_value = self.payload
        self.catalog.book(self.args)
        request.assert_not_called()
        result = self.adapter.read(self.args)
        self.assertEqual(result['live']['ask'], 7 / 3)
        self.assertIsNone(result['live']['bid'])
        self.assertEqual(result['history']['windows']['7d']['volume'], 5)
        self.assertEqual(result['history']['windows']['90d']['volume'], 5)
        self.assertEqual(result['history']['windows']['7d']['median'], 16)
        self.loader.assert_called_once_with(core.BASE + '/orders/itemId/part')
        self.adapter.read(dict(self.args, force=True))
        self.assertEqual(self.loader.call_count, 2)
        request.assert_called_once_with('https://api.warframe.market/v1/items/part/statistics')

    @patch('market_analysis.request_json')
    def test_unselected_variant_never_blends_prices(self, request):
        self.item['max_rank'] = 5
        self.assertFalse(self.adapter.read(self.args)['complete'])
        self.loader.assert_not_called()
        request.assert_not_called()

    @patch('market_analysis.request_json')
    def test_sources_fail_independently_and_fallback_stays_stale(self, request):
        request.side_effect = RuntimeError('404')
        first = self.adapter.read(self.args)
        self.assertIsNone(first['history'])
        self.assertFalse(first['live']['stale'])
        request.side_effect = None
        request.return_value = self.payload
        self.loader.side_effect = RuntimeError('429')
        fallback = self.adapter.read(dict(self.args, force=True))
        self.assertTrue(fallback['live']['stale'])
        self.assertEqual(fallback['live']['checked'], first['live']['checked'])
        self.assertTrue(fallback['history']['windows']['7d'])
        self.adapter.cache.clock = lambda: time.time() + 1800
        request.side_effect = RuntimeError('503')
        self.assertTrue(self.adapter.read(self.args)['history']['stale'])

    @patch('core.log_event')
    @patch('core.urllib.request.urlopen')
    def test_429_shared_public_cooldown_without_retry(self, http, _log):
        # Both endpoints must go through the same mocked HTTP transport here.
        self.engine.public_order_market = PublicOrderMarket()
        http.side_effect = HTTPError('mock', 429, 'rate limited', {'Retry-After': '37'}, None)
        self.addCleanup(http.side_effect.close)
        with (patch.object(core, '_api_last_call', 0), patch.object(core, '_public_resume', 0),
              patch('core.time.monotonic', return_value=100) as clock):
            result = self.adapter.read(self.args)
            self.assertIsNone(result['live'])
            self.assertIsNone(result['history'])
            self.assertEqual(result['retry_after'], 37)
            with self.assertRaisesRegex(RuntimeError, '429'):
                core.request_json(core.BASE + '/items')
            self.assertEqual(http.call_count, 1)
            clock.return_value = 137
            self.assertEqual(core.public_cooldown(), 0)
            core._backoff({})
            self.assertEqual(core.public_cooldown(), 60)
