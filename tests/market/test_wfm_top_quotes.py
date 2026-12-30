import tempfile
import threading
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

import core
from relic_prices import RelicPriceCache, fetch_reward_price

EMPTY = {'data': {'sell': [], 'buy': []}}
PRICE = {'data': {'sell': [{'platinum': 18, 'perTrade': 3}], 'buy': []}}


class TopQuotes(unittest.TestCase):
    def setUp(self):
        cache = patch.dict(core._empty_top, clear=True)
        cache.start()
        self.addCleanup(cache.stop)
        self.item = core.Item('part', 'Recipes', '', 1, slug='test_part')

    def test_inventory_ocr_and_reward_share_one_inflight_read(self):
        # Wait until both consumers actually joined, without scheduling sleeps.
        joined = threading.Barrier(3)

        class ObservedFlight(Future):
            def result(self, timeout=None):
                joined.wait(3)
                return super().result(timeout=3)

        def transport(url):
            joined.wait(3)
            return PRICE

        with patch('core.Future', ObservedFlight), patch('core.request_json', side_effect=transport) as read:
            with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(2) as pool:
                cache = RelicPriceCache(path=Path(tmp)/'ocr.json')
                try:
                    inventory = pool.submit(core.fetch_top_orders, self.item)
                    reward = pool.submit(fetch_reward_price, self.item.slug)
                    cache.schedule([self.item.slug], urgent=True)
                    inventory.result()
                    self.assertEqual(reward.result()['sell'], 18)
                    cache._queue.join()
                    self.assertEqual(cache.snapshot(self.item.slug)['sell'], 18)
                finally:
                    cache.stop()
            read.assert_called_once_with(core.BASE + '/orders/item/test_part/top')
            self.assertEqual(self.item.sell_unit, 6)

    def test_empty_shared_until_expiry_and_positive_never_pinned(self):
        with patch('core.time.monotonic', return_value=100) as now, patch(
                'core.request_json', side_effect=[EMPTY, PRICE, PRICE]) as read:
            core.fetch_top_orders(self.item)
            checked = self.item.price_checked
            now.return_value += core.EMPTY_TOP_TTL - 1
            self.assertIsNone(fetch_reward_price(self.item.slug)['sell'])
            core.fetch_top_orders(self.item)
            self.assertEqual(self.item.price_checked, checked)
            self.assertEqual(read.call_count, 1)
            now.return_value += 1
            core.fetch_top_orders(self.item)
            self.assertEqual(self.item.best_sell, 18)
            fetch_reward_price(self.item.slug)
            self.assertEqual(read.call_count, 3)

    def test_failures_do_not_clear_previous_quote_or_poison_next_read(self):
        for failure in (TimeoutError(), RuntimeError('HTTP 429'), None, {'data': {}},
                        {'data': {'sell': []}}, {'data': {'sell': [{}], 'buy': []}},
                        {'error': 'unknown', **EMPTY}, {'data': []}):
            with self.subTest(failure=failure), patch('core.request_json', side_effect=[failure, PRICE]) as read:
                self.item.best_sell, self.item.price_checked = 12, 42
                with self.assertRaises((TimeoutError, RuntimeError)):
                    core.fetch_top_orders(self.item)
                self.assertEqual((self.item.best_sell, self.item.price_checked), (12, 42))
                self.assertEqual(fetch_reward_price(self.item.slug)['sell'], 18)
                self.assertEqual(read.call_count, 2)

    def test_scope_and_variant_keys_and_full_book_are_independent(self):
        with patch('core.request_json', return_value=EMPTY) as read:
            core.top_quote('part')
            core.top_quote('other')
            core.top_quote('part', rank=0)
            core.top_quote('part', charges=2)
            core.top_quote('part', params=[('a', 1), ('b', 2)])
            core.top_quote('part', params=[('b', 2), ('a', 1)])
            with patch.dict(core.HEADERS, Platform='xbox'):
                core.top_quote('part')
            self.assertEqual(read.call_count, 6)
            core.fetch_top_orders(self.item)
            read.side_effect = [{'data': [{'id': 'offline'}]}, EMPTY]
            self.assertEqual(core.fetch_item_orders(self.item), [{'id': 'offline'}])

    def test_at_capacity_join_existing_and_release_slot_on_failure(self):
        started, joined, waiting = threading.Event(), threading.Event(), threading.Event()

        class ObservedFlight(Future):
            def result(self, timeout=None):
                joined.set()
                return super().result(timeout=3)

        class ObservedCondition(threading.Condition):
            def wait(self, timeout=None):
                waiting.set()
                return super().wait(timeout=3)

        def transport(url):
            if url.endswith('/part/top'):
                started.set()
                self.assertTrue(joined.wait(3) and waiting.wait(3))
                raise TimeoutError()
            return PRICE

        with patch('core.Future', ObservedFlight), patch('core._MAX_TOP_FLIGHTS', 1), \
                patch('core._top_condition', ObservedCondition()), patch('core.request_json', side_effect=transport) as read:
            with ThreadPoolExecutor(3) as pool:
                first = pool.submit(core.top_quote, 'part')
                self.assertTrue(started.wait(3))
                queued = pool.submit(core.top_quote, 'other')
                duplicate = pool.submit(core.top_quote, 'part')
                for job in (first, duplicate):
                    with self.assertRaises(TimeoutError):
                        job.result(timeout=5)
                self.assertEqual(queued.result(timeout=5)[0], (18, 3))
            self.assertEqual(read.call_count, 2)
            self.assertFalse(core._top_flights)

    def test_bounded_empty_cache(self):
        with patch('core._MAX_EMPTY_TOP', 2), patch('core.request_json', return_value=EMPTY) as read:
            for slug in ('a', 'b', 'c', 'c', 'a'):
                core.top_quote(slug)
            self.assertEqual(read.call_count, 4)
            self.assertEqual(len(core._empty_top), 2)
            self.assertFalse(core._top_flights)

    def test_relic_cache_short_empty_ttl_then_error_preserves_stale(self):
        clock = Mock(return_value=100)
        fetch = Mock(side_effect=[{'sell': None, 'buy': None}, {}, {'sell': 5, 'buy': None}])
        with tempfile.TemporaryDirectory() as tmp:
            cache = RelicPriceCache(path=Path(tmp)/'quotes.json', fetcher=fetch, clock=clock)
            try:
                def load():
                    cache.schedule(['part'], urgent=True)
                    cache._queue.join()
                    return cache.snapshot('part')
                self.assertEqual(load()['status'], 'fresh')
                load()
                self.assertEqual(fetch.call_count, 1)
                clock.return_value += core.EMPTY_TOP_TTL
                self.assertEqual(load()['status'], 'stale')
                self.assertEqual(fetch.call_count, 2)
                clock.return_value += 100
                self.assertEqual(load()['sell'], 5)
            finally:
                cache.stop()
