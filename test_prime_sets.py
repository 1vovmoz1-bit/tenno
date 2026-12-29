"""Public set endpoint fixtures, with a compact catalog and no network or private orders."""
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

from core import BASE, DETAILS_TTL, Item
from inventory_prices import InventoryPriceCache
from planner import MAX_PRICE_AGE
from prime_sets import PrimeSetCatalog


class PrimeSetsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'sets.json'
        self.time = 123456.
        self.prices = InventoryPriceCache(Path(tmp.name) / 'prices.json', now=lambda: self.time)
        self.root = {'id': 'root', 'slug': 'alpha_prime_set', 'tags': ['prime', 'set'],
                     'i18n': {'en': {'name': 'Alpha Prime Set'}, 'ru': {'name': 'Альфа Прайм'}}}
        self.part = {'id': 'first', 'slug': 'unrelated_handle', 'gameRef': '/Lotus/TestA',
                     'i18n': {'ru': {'name': 'Рукоять'}}}
        self.second = {'id': 'second', 'slug': 'beta_blueprint', 'gameRef': '/Lotus/TestB'}
        self.catalog = [self.root, self.part, self.second]
        self.members = [dict(self.part, quantityInSet=2, tradable=True),
                        dict(self.root, setRoot=True, setParts=['root', 'first', 'second'], tradable=True),
                        dict(self.second, quantityInSet=1)]
        self.loader = Mock(side_effect=lambda url: {'data': {'id': 'root', 'items': self.members}})
        def fetch(item):
            item.price_checked = self.time
            item.best_sell = {'root': 90., 'first': 17., 'second': None}[item.market_id]
        self.quotes = Mock(side_effect=fetch)
        self.sets = self.service()
        self.owned = Item('private-key', 'Recipes', '/Lotus/TestA', 200, market_id='first', slug=self.part['slug'])

    def service(self):
        return PrimeSetCatalog(self.path, loader=self.loader, quote_loader=self.quotes, now=lambda: self.time)

    def rows(self, **kw):
        return self.sets.rows(self.catalog, [self.owned], [], self.prices, **kw)

    def refresh(self):
        self.sets.refresh('alpha_prime_set', self.catalog, self.prices)

    def test_selected_lookup_reads_single_unit_asks_and_reuses_public_cache(self):
        self.assertFalse(self.rows()[0]['composition_known'])
        self.loader.assert_not_called()
        self.quotes.assert_not_called()
        before = deepcopy(self.owned)
        self.refresh()
        self.loader.assert_called_once_with(BASE + '/item/alpha_prime_set/set')
        self.assertEqual(self.quotes.call_count, 3)
        row = self.rows()[0]
        self.assertEqual((row['composition_known'], row['name'], row['tradable'], row['sell_unit'],
                          row['price_checked']), (True, 'Альфа Прайм', True, 90., self.time))
        a, b = row['parts']
        self.assertEqual((a['id'], a['game_ref'], a['name'], a['quantity'], a['sell_unit'], a['tradable']),
                         ('first', '/Lotus/TestA', 'Рукоять', 2, 17., True))
        self.assertIsNone(b['sell_unit'])
        self.assertIsNone(b['price_checked'])
        self.assertIsNone(b['tradable'])
        self.assertEqual(before, self.owned)
        self.sets = self.service()
        self.refresh()
        self.assertEqual(self.quotes.call_count, 3)
        self.loader.assert_called_once()
        persisted = self.path.read_text(encoding='utf-8')
        self.assertNotIn('private-key', persisted)
        self.assertNotIn('i18n', persisted)

    def test_relevance_and_compact_catalog_explicit_metadata(self):
        self.catalog = self.members
        self.assertTrue(self.rows()[0]['composition_known'])
        self.assertEqual(self.sets.rows(self.catalog, [], [], self.prices), [])
        for order in ({'itemId': 'root', 'type': 'sell', 'visible': False},
                      {'itemId': 'second', 'type': 'sell', 'visible': True}):
            self.assertEqual(len(self.sets.rows(self.catalog, [], [order], self.prices)), 1)
        self.assertEqual(len(self.sets.rows(self.catalog, [], [], self.prices,
                                            selected={'alpha_prime_set'})), 1)
        self.assertFalse(self.sets.rows(self.catalog, [], [{'itemId': 'root', 'type': 'buy'}], self.prices))
        self.loader.assert_not_called()

    def test_malformed_or_ambiguous_relationship_never_becomes_a_set(self):
        for changed in (
            lambda m: m.pop(),
            lambda m: m[0].pop('quantityInSet'),
            lambda m: m[0].update(quantityInSet=True),
            lambda m: m[0].update(quantityInSet=0),
            lambda m: m[2].update(slug=m[0]['slug']),
            lambda m: m[2].update(id='first'),
            lambda m: m[2].update(gameRef='/Other'),
            lambda m: m[1].update(setRoot=False),
            lambda m: m[1].update(setParts=['first']),
            lambda m: m[1].update(setParts=['first', 'first', 'second']),
            lambda m: m[2].update(setRoot=True),
        ):
            with self.subTest(change=changed):
                members = deepcopy(self.members)
                changed(members)
                self.loader.side_effect = lambda _: {'data': {'id': 'root', 'items': members}}
                with self.assertRaises(ValueError):
                    self.refresh()
                self.assertFalse(self.path.exists())
                self.assertEqual(self.rows()[0]['parts'], [])
        self.quotes.assert_not_called()

    def test_identifiers_and_current_catalog_must_agree(self):
        self.loader.side_effect = lambda _: {'data': {'id': 'other', 'items': self.members}}
        with self.assertRaises(ValueError):
            self.refresh()
        self.loader.reset_mock()
        for bad_slug in ('not_in_catalog', '../alpha_prime_set', self.part['slug']):
            with self.assertRaises(ValueError):
                self.sets.refresh(bad_slug, self.catalog, self.prices)
        self.catalog.append(dict(self.root, slug='ambiguous_prime_set'))
        with self.assertRaises(ValueError):
            self.refresh()
        self.loader.assert_not_called()
        self.quotes.assert_not_called()

    def test_cannot_override_new_catalog_with_partial_or_stale_members(self):
        self.members[1].pop('setParts')
        self.root['setParts'] = ['first', 'second', 'absent']
        with self.assertRaises(ValueError):
            self.refresh()
        self.root['setParts'] = ['first', 'second']
        self.part['quantityInSet'] = 3
        with self.assertRaises(ValueError):
            self.refresh()
        self.quotes.assert_not_called()

    def test_current_catalog_can_revoke_cached_tradability(self):
        self.refresh()
        self.root['tradable'] = self.part['tradable'] = False
        row = self.rows()[0]
        self.assertIs(row['tradable'], False)
        self.assertIs(row['parts'][0]['tradable'], False)

    def test_expired_composition_changed_identity_and_corrupt_file(self):
        self.refresh()
        self.time += DETAILS_TTL + 1
        self.assertFalse(self.rows()[0]['composition_known'])
        self.time -= DETAILS_TTL + 1
        self.part['slug'] = 'renamed_handle'
        self.assertFalse(self.rows()[0]['composition_known'])
        self.path.write_text('{', encoding='utf-8')
        self.sets = self.service()
        self.assertFalse(self.rows()[0]['composition_known'])

    def test_expired_offline_or_invalid_quotes_are_unknown(self):
        self.refresh()
        key = self.prices.key(self.owned)
        original = self.prices.entries[key]
        for edit in ({'timestamp': self.time - MAX_PRICE_AGE - 1}, {'scope': 'visible'},
                     {'timestamp': self.time + 100}, {'sell': float('nan')}, {'sell': 0},
                     {'sell_per_trade': 2}, {'sell_per_trade': '2'}, {'sell_per_trade': False}):
            with self.subTest(edit=edit):
                self.prices.entries[key] = {**original, **edit}
                part = self.rows()[0]['parts'][0]
                self.assertIsNone(part['sell_unit'])
                self.assertIsNone(part['price_checked'])
        self.time += MAX_PRICE_AGE + 1
        self.refresh()
        self.assertEqual(self.quotes.call_count, 6)
        self.loader.assert_called_once()

    def test_still_resolves_set_by_confirmed_catalog_slug_without_tags(self):
        self.root.pop('tags')
        self.assertEqual(self.rows()[0]['slug'], 'alpha_prime_set')
        self.members[1].pop('tradable')
        self.refresh()
        self.assertIsNone(self.rows()[0]['tradable'])

    def test_concurrent_selected_refreshes_reuse_completed_entries(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda _: self.refresh(), range(3)))
        self.loader.assert_called_once()
        self.assertEqual(self.quotes.call_count, 3)
        self.assertIsInstance(json.loads(self.path.read_text(encoding='utf-8')), dict)

    def test_partial_quote_failure_can_resume_without_repeating_successes(self):
        fetch = self.quotes.side_effect
        def fail_second(item):
            if item.market_id == 'first':
                raise RuntimeError('Сервис временно недоступен')
            fetch(item)
        self.quotes.side_effect = fail_second
        with self.assertRaises(RuntimeError):
            self.refresh()
        self.assertTrue(self.rows()[0]['composition_known'])
        self.assertIsNone(self.rows()[0]['parts'][0]['sell_unit'])
        self.quotes.side_effect = fetch
        self.refresh()
        self.loader.assert_called_once()
        self.assertEqual(self.quotes.call_count, 4)
        self.assertEqual(self.rows()[0]['parts'][0]['sell_unit'], 17.)


if __name__ == '__main__':
    unittest.main()
