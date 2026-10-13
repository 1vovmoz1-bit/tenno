"""Relic fast path: deterministic, offline, synthetic regression/latency tests."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from PIL import Image
from relic_scanner import best_catalog_match, catalog_index, recognize_rewards_quick
from relic_prices import RelicPriceCache


class FastRewardsTests(unittest.TestCase):
    def test_thousands_of_catalog_entries_indexed_once_and_exact(self):
        catalog=[{'slug':f'mock_part_{i}', 'i18n':{'en':{'name':f'Mock Prime Part {i} Barrel'}}}
                 for i in range(5000)]
        start=time.perf_counter()
        idx=catalog_index(catalog)
        self.assertIs(idx, catalog_index(catalog))
        matches=[best_catalog_match(['Mock Prime Part 3555 Barrel'],catalog) for _ in range(4)]
        self.assertEqual([m.slug for m in matches],['mock_part_3555']*4)
        # Performance sanity check, not a promise of in-game OCR latency.
        self.assertLess(time.perf_counter()-start,3.0)

    def test_parallel_four_slots_finish_below_sequential_mock(self):
        catalog=[{'slug':'part','i18n':{'en':{'name':'Test Prime Barrel'}}}]
        image=Image.new('RGB',(1600,900))
        def fake_ocr(_):
            time.sleep(.12)
            return ['Test Prime Barrel']
        started=time.perf_counter()
        matches=recognize_rewards_quick(image,catalog,ocr_func=fake_ocr)
        elapsed=time.perf_counter()-started
        self.assertEqual([m.slug for m in matches],['part']*4)
        self.assertLess(elapsed,.42)

    def test_never_guess_ambiguous_ocr(self):
        c=[{'slug':'part_a','i18n':{'en':{'name':'Prime Barrel Alpha'}}},
           {'slug':'part_b','i18n':{'en':{'name':'Prime Barrel Alphb'}}}]
        result=best_catalog_match(['Prime Barrel Alph'],c)
        self.assertFalse(result.slug)

    def test_prices_are_offline_first_persist_and_show_age(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'prices.json'
            release=threading.Event()
            updated=threading.Event()
            def fetch(slug):
                release.wait(2)
                return {'sell':42.,'buy':35.}
            cache=RelicPriceCache(path=path, fetcher=fetch,
                                   on_update=lambda slug,row:updated.set())
            try:
                self.assertEqual(cache.snapshot('prime_barrel')['status'],'not_cached')
                cache.schedule(['prime_barrel','prime_barrel'])
                t=time.perf_counter()
                self.assertIsNone(cache.snapshot('prime_barrel')['sell'])
                self.assertLess(time.perf_counter()-t,.05)
                release.set()
                self.assertTrue(updated.wait(2))
                row=cache.snapshot('prime_barrel')
                self.assertEqual(row['sell'],42.)
                self.assertEqual(row['buy'],35.)
                self.assertEqual(row['status'],'fresh')
                self.assertTrue(path.exists())
            finally:
                cache.stop()
            restarted=RelicPriceCache(path=path,fetcher=fetch)
            try:self.assertEqual(restarted.snapshot('prime_barrel')['sell'],42.)
            finally:restarted.stop()

    def test_invalid_slug_never_triggers_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            cache=RelicPriceCache(path=Path(tmp)/'prices.json',fetcher=lambda slug:calls.append(slug))
            try:
                cache.schedule(['../../cookies', 'https://example.com','',None])
                time.sleep(.05)
                self.assertFalse(calls)
                self.assertEqual(cache.snapshot('../../cookies')['status'],'unavailable')
            finally:cache.stop()

if __name__=='__main__':unittest.main()
