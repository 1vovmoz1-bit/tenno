"""Focused inventory cache and nonblocking price scheduling regression tests."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from dataclasses import dataclass
from types import SimpleNamespace

from inventory_prices import InventoryPriceCache
from electron_bridge import Engine


@dataclass
class StubItem:
    key: str = 'mod|0'
    slug: str = 'example_mod'
    market_id: str = 'wfm-123'
    market_candidate_slug: str = ''
    rank: int = 0
    charges: int | None = None
    best_sell: float | None = None
    best_buy: float | None = None
    sell_per_trade: int = 1
    buy_per_trade: int = 1
    price_checked: float | None = None


class PriceCacheTests(unittest.TestCase):
    def test_persists_and_restores_valid_price(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'prices.json'
            cache=InventoryPriceCache(path, now=lambda:1000)
            item=StubItem(best_sell=35,best_buy=24,price_checked=1000)
            cache.save(item)
            newer=InventoryPriceCache(path,now=lambda:1100)
            row=StubItem()
            self.assertTrue(newer.apply(row))
            self.assertEqual((row.best_sell,row.best_buy,row.price_checked),(35,24,1000))
            self.assertIsNotNone(newer.get(row,fresh=True))

    def test_variant_and_ttl(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'prices.json'
            cache=InventoryPriceCache(path,now=lambda:1000)
            cache.save(StubItem(best_sell=99,price_checked=1000))
            self.assertIsNone(cache.get(StubItem(rank=1)))
            later=InventoryPriceCache(path,now=lambda:1000+1900)
            self.assertIsNone(later.get(StubItem(),fresh=True))
            self.assertTrue(later.apply(StubItem()))
            stale=InventoryPriceCache(path,now=lambda:1000+8*86400)
            self.assertIsNone(stale.get(StubItem()))

    def test_confirmed_empty_expires_quickly_without_expiring_one_sided_prices(self):
        with tempfile.TemporaryDirectory() as directory:
            clock = [1000]
            cache = InventoryPriceCache(Path(directory)/'prices.json', now=lambda:clock[0])
            empty = StubItem(price_checked=1000)
            seller = StubItem(rank=1, best_sell=8, price_checked=1000)
            buyer = StubItem(rank=2, best_buy=6, price_checked=1000)
            for item in (empty, seller, buyer):
                cache.save(item)
            clock[0] += 29
            self.assertIsNotNone(cache.get(empty, fresh=True))
            clock[0] += 2
            self.assertIsNone(cache.get(empty, fresh=True))
            self.assertIsNotNone(cache.get(empty))
            self.assertIsNotNone(cache.get(seller, fresh=True))
            self.assertIsNotNone(cache.get(buyer, fresh=True))
            cache.entries[cache.key(empty)].pop('buy')
            self.assertIsNone(cache.get(empty, fresh=True))

    def test_read_only_exact_name_candidate_price_is_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            cache=InventoryPriceCache(Path(directory)/'prices.json',now=lambda:1000)
            reference=StubItem(slug='',market_id='',market_candidate_slug='exact_english_name',best_sell=19,price_checked=1000)
            cache.save(reference)
            self.assertTrue(cache.apply(StubItem(slug='',market_id='',market_candidate_slug='exact_english_name')))
            self.assertIsNone(cache.get(StubItem(slug='exact_english_name',market_id='verified-id')))

    def test_unlisted_market_item_does_not_generate_price(self):
        with tempfile.TemporaryDirectory() as directory:
            cache=InventoryPriceCache(Path(directory)/'prices.json')
            self.assertIsNone(cache.key(StubItem(slug='')))
            self.assertIsNone(cache.key(StubItem(market_id='')))

    def test_queue_nonblocking_validated_and_deduplicated(self):
        from queue import Queue
        item=StubItem()
        engine=Engine.__new__(Engine)
        import threading
        engine.lock=threading.RLock()
        engine.items=[item]
        engine._price_pending=set()
        engine._price_queue=Queue()
        engine._price_priority=Queue()
        engine.price_cache=SimpleNamespace(get=lambda *_args, **_kw:None)
        self.assertEqual(engine.prices_start({'keys':[item.key,item.key,'invalid']}),{'queued':1,'requested':3})
        self.assertEqual(engine.prices_start({'keys':[item.key]}),{'queued':0,'requested':1})
        self.assertEqual(engine._price_queue.get_nowait(),(item.key,False))
        self.assertEqual(engine.prices_start({'keys':[item.key],'priority':True}),{'queued':0,'requested':1})
        self.assertEqual(engine._price_priority.get_nowait(),(item.key,False))
        with self.assertRaises(ValueError):engine.prices_start({'keys':['x']*251})


if __name__=='__main__':unittest.main()
