"""Public market terminal regressions. All WFM requests use fixture responses."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import core
from market_catalog import MarketCatalog
from order_market import PublicOrderMarket


def product(identifier, slug, ru, en, **data):
    return {'id': identifier, 'slug': slug, 'i18n': {
        'ru': {'name': ru}, 'en': {'name': en, 'thumb': 'fixture/thumb.png'}}, **data}


def offer(side, price, player, **fields):
    status = fields.pop('status', 'online')
    return {'type': side, 'platinum': price, 'quantity': 6,
            'user': {'slug': player, 'status': status, 'ingameName': player},
            'updatedAt': '2025-03-01T10:00:00Z', **fields}


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        directory_patch = patch.object(core, 'CACHE_DIR', self.directory)
        directory_patch.start()
        self.addCleanup(directory_patch.stop)
        self.mod = product('mod', 'fixture_mod', 'Звёздный мод', 'Unusual Title', tags=['mod'],
                           maxRank=10, maxCharges=3, subtypes=['catalog_only'])
        self.relic = product('relic', 'fixture_relic', 'Звёздная реликвия', 'Fixture Relic', tags=['relic'])
        self.part = product('part', 'weapon_blueprint', 'Чертёж оружия', 'Weapon Blueprint', tags=['blueprint'])
        self.rows = [self.mod, self.relic, self.part]
        self.clock = 10000
        self.loader = Mock(return_value={'data': []})
        self.market = PublicOrderMarket(loader=self.loader, clock=lambda: self.clock, ttl=90)
        self.engine = SimpleNamespace(catalog=self.rows, metadata={}, lock=threading.RLock(),
                                      market_by_id={row['id']: row for row in self.rows},
                                      _catalog_stamp=(time.time_ns(), 1234, 1),
                                      _refresh_market_catalog=Mock(), public_order_market=self.market,
                                      trade=SimpleNamespace(username='me'))
        self.catalog = MarketCatalog(self.engine)
        self.detail = {'data': {'id': 'mod', 'slug': 'fixture_mod', 'tradable': True, 'bulkTradable': True,
                                'maxRank': 5, 'maxCharges': 3, 'maxAmberStars': 2, 'maxCyanStars': 4,
                                'subtypes': ['small', 'large']}}
        patch_network = patch.object(core, 'request_json', return_value=self.detail)
        self.network = patch_network.start()
        self.addCleanup(patch_network.stop)

    def test_search_and_resolve_keep_both_names_and_search_aliases(self):
        self.mod['i18n']['ru']['aliases'] = ['Прозвище мода']
        self.mod['search_alias'] = 'Legacy Nickname'
        for term in ('Прозвище', 'Legacy Nickname', 'Unusual Title'):
            row, = self.catalog.search({'query': term})['items']
            self.assertEqual((row['name'], row['name_ru'], row['name_en']),
                             ('Звёздный мод', 'Звёздный мод', 'Unusual Title'))
            self.assertIn('Прозвище мода', row['aliases'])
        detail = self.catalog.resolve({'item_id': 'mod', 'subtype': 'small'})
        self.assertEqual(detail['aliases'], row['aliases'])
        self.assertEqual(detail['subtype'], 'small')
        self.assertEqual(detail['subtype_labels']['small'], 'Малый размер')

    def test_detail_names_fill_catalog_gaps_and_become_searchable_offline(self):
        del self.mod['i18n']['ru']
        self.mod['search_alias'] = 'Legacy Nickname'
        self.detail['data'].update(i18n={
            'ru': {'name': 'Мод с рынка', 'aliases': ['Народное имя']},
            'en': {'name': 'Other Title', 'alias': 'Nickname', 'description': 'not cached'},
        })
        self.assertEqual(self.catalog.search({'query': 'Народное'})['total'], 0)
        resolved = self.catalog.resolve({'item_id': 'mod'})
        self.assertEqual((resolved['name'], resolved['name_ru'], resolved['name_en']),
                         ('Мод с рынка', 'Мод с рынка', 'Unusual Title'))
        self.assertCountEqual(resolved['aliases'], ['Legacy Nickname', 'Other Title', 'Народное имя', 'Nickname'])
        cached = core.load_detail_cache()[self.mod['slug']]['detail']
        self.assertNotIn('i18n', cached)
        for catalog in (self.catalog, MarketCatalog(self.engine)):
            for term in ('Мод с рынка', 'Народное', 'Other Title', 'Legacy Nickname'):
                row, = catalog.search({'query': term})['items']
                self.assertEqual(row['name'], resolved['name'])
                self.assertEqual(row['aliases'], resolved['aliases'])
            self.assertEqual(catalog.resolve({'item_id': 'mod'})['name'], resolved['name'])
        self.assertNotIn('ru', self.mod['i18n'])
        self.network.assert_called_once()

    def test_detail_english_name_and_alias_survive_inventory_attachment(self):
        del self.mod['i18n']['en']
        self.mod['gameRef'] = '/Lotus/Mods/Example'
        self.detail['data'].update(name_en='Original English', aliases=['Other Label'])
        row = self.catalog.resolve({'item_id': 'mod'})
        item = core.Item(key='local', source='Mods', game_ref=self.mod['gameRef'], quantity=1)
        core.attach_catalog([item], self.rows)
        self.assertEqual((row['name'], row['name_en']), ('Звёздный мод', 'Original English'))
        self.assertEqual((item.name, item.name_en, item.aliases), (row['name'], row['name_en'], ['Other Label']))
        self.network.assert_called_once()

    def test_wrong_cached_identity_never_contributes_names(self):
        del self.mod['i18n']['ru']
        self.network.side_effect = RuntimeError('offline')
        for item_id, slug in (('other', self.mod['slug']), ('mod', 'other_slug')):
            with self.subTest(item_id=item_id, slug=slug):
                detail = dict(id=item_id, slug=slug, name_ru='Чужой мод', aliases=['Unrelated'])
                core.save_detail_cache({self.mod['slug']: {'timestamp': time.time(), 'detail': detail}})
                catalog = MarketCatalog(self.engine)
                self.assertEqual(catalog.search({'query': 'Unrelated'})['total'], 0)
                row = catalog.resolve({'item_id': 'mod'})
                self.assertTrue(row['stale'])
                self.assertEqual((row['name'], row['aliases']), ('Unusual Title', []))

    def test_metadata_translation_survives_english_only_catalog_and_late_refresh(self):
        self.mod['gameRef'] = '/Lotus/StoreItems/Mods/Example'
        del self.mod['i18n']['ru']
        self.engine.metadata = {'/lotus/mods/example': {'name': 'Original WFCD Title'}}
        self.catalog.search({'query': 'Original WFCD'})
        self.engine.metadata['/lotus/mods/example']['name_ru'] = 'Игровой мод'
        self.catalog.invalidate_names()
        for term in ('игровой', 'Original WFCD Title', 'Unusual Title'):
            row, = self.catalog.search({'query': term})['items']
            self.assertEqual(row['name'], 'Игровой мод')
            self.assertEqual(row['name_en'], 'Unusual Title')
        self.assertEqual(self.catalog.resolve({'item_id': 'mod'})['name'], 'Игровой мод')

    def test_explicit_locale_wins_over_legacy_cyrillic_and_opaque_translations(self):
        self.mod.update(gameRef='/Lotus/Mods/Example', name='Старое название',
                        name_ru='mod_untranslated_07', name_en=self.mod['slug'])
        self.mod['i18n'] = {'en': {'name':'English Original'}, 'ru': {'name':self.mod['id']}}
        self.engine.metadata = {'/lotus/mods/example': {'name_ru':'Точный перевод'}}
        for term in ('English Original', 'Старое название'):
            row, = self.catalog.search({'query':term})['items']
            self.assertEqual((row['name_ru'], row['name_en']), ('Точный перевод', 'English Original'))
            self.assertIn('Старое название', row['aliases'])

    def test_missing_titles_never_show_a_slug(self):
        del self.mod['i18n']
        row, = self.catalog.search({'query': self.mod['slug']})['items']
        self.assertEqual((row['name'], row['name_ru'], row['name_en']), ('Неизвестный предмет', '', ''))

    def test_search_global_bilingual_no_inventory_or_order_fetch(self):
        for phrase in ('звездный', 'Title UNUS', 'fixture_mod'):
            result = self.catalog.search({'query': phrase})
            self.assertEqual([x['item_id'] for x in result['items']], ['mod'])
            self.assertEqual(result['items'][0]['image'], 'wfm/fixture/thumb.png')
            self.assertEqual(result['items'][0]['link'], 'https://warframe.market/items/fixture_mod')
        result = self.catalog.search({'query': 'звёзд', 'category': 'relics'})
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['items'][0]['item_id'], 'relic')
        page = self.catalog.search({'limit': 1, 'offset': 1})
        self.assertEqual(page['total'], 3)
        self.assertEqual(len(page['items']), 1)
        self.assertFalse(page['stale'])
        self.loader.assert_not_called()
        self.network.assert_not_called()
        self.engine._refresh_market_catalog.assert_not_called()
        self.engine.catalog = [self.part]
        self.assertEqual(self.catalog.search({})['total'], 1)

    def test_stale_catalog_and_force_refresh_failure(self):
        self.engine._catalog_stamp = (int((time.time() - core.CATALOG_TTL - 10) * 1e9), 1, 1)
        self.assertTrue(self.catalog.search({})['stale'])
        self.engine._refresh_market_catalog.side_effect = RuntimeError('offline')
        result = self.catalog.search({'force': True})
        self.assertEqual(result['total'], 3)
        self.assertTrue(result['stale'])
        self.engine._refresh_market_catalog.assert_called_once_with(force=True)
        self.engine.catalog = []
        with self.assertRaises(RuntimeError):
            self.catalog.search({})

    def test_full_metadata_for_checked_catalog_ids_only(self):
        resolved = self.catalog.resolve({'item_id': 'mod', 'rank': 0, 'subtype': 'small'})
        self.assertEqual((resolved['rank'], resolved['max_rank'], resolved['max_cyan_stars']), (0, 5, 4))
        self.assertTrue(resolved['bulk'] and resolved['tradable'])
        self.assertFalse(resolved['stale'])
        self.assertEqual(resolved['subtypes'], ['small', 'large'])
        self.network.assert_called_once_with(core.BASE + '/itemId/mod')
        for variant in ({'rank': 6}, {'rank': False}, {'charges': 4}, {'amber_stars': -1},
                        {'cyan_stars': '1'}, {'subtype': 'catalog_only'}, {'variant': {'rank': 2}}):
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                self.catalog.book({'item_id': 'mod', **variant})
        for item_id in ('unlisted', '../auth', None):
            with self.assertRaises(ValueError):
                self.catalog.resolve({'item_id': item_id})
        self.network.assert_called_once()
        self.loader.assert_not_called()

    def test_fresh_full_response_clears_obsolete_compact_variants(self):
        self.detail['data'] = {'id': 'mod', 'slug': 'fixture_mod', 'tradable': False}
        resolved = self.catalog.resolve({'item_id': 'mod'})
        self.assertFalse(resolved['tradable'])
        self.assertFalse(resolved['bulk'])
        self.assertIsNone(resolved['max_rank'])
        self.assertEqual(resolved['subtypes'], [])
        with self.assertRaises(ValueError):
            self.catalog.resolve({'item_id': 'mod', 'rank': 0})

    def test_malformed_or_wrong_item_cannot_authorize_creation(self):
        self.detail['data']['maxRank'] = '5'
        self.assertTrue(self.catalog.resolve({'item_id': 'mod'})['stale'])
        self.detail['data']['id'] = 'other'
        result = self.catalog.resolve({'item_id': 'mod', 'force': True})
        self.assertTrue(result['stale'])
        self.assertEqual(result['item_id'], 'mod')

    def test_shared_snapshot_exact_variants_unit_prices_status_and_ownership(self):
        variant = dict(rank=2, charges=1, subtype='small', amberStars=0, cyanStars=1)
        self.loader.return_value['data'] = [
            offer('sell', 7, 'seller', perTrade=3, **variant),
            offer('sell', 1, 'offline', status='offline', **variant),
            offer('buy', 14, 'buyer', perTrade=2, **variant),
            offer('sell', 100, 'other_size', **{**variant, 'subtype': 'large'}),
            offer('sell', 2, 'other_rank', **{**variant, 'rank': 1}),
            offer('sell', 2, 'other_charges', **{**variant, 'charges': 0}),
            offer('sell', 2, 'other_star', **{**variant, 'amberStars': 2}),
            offer('sell', 2, 'other_cyan', **{**variant, 'cyanStars': 2}),
            offer('sell', 5, 'me', **variant),
            offer('sell', 2, 'hidden', visible=False, **variant),
        ]
        # The existing inventory/order panel warms the same public-item snapshot.
        self.market.fetch(item_id='mod', rank=2, own_name='me')
        self.clock += 30
        result = self.catalog.book({'item_id': 'mod', 'rank': 2, 'subtype': 'small',
                                    'charges': 1, 'amber_stars': 0, 'cyan_stars': 1})
        self.assertEqual([x['name'] for x in result['sellers']], ['seller', 'offline'])
        self.assertEqual([x['name'] for x in result['buyers']], ['buyer'])
        self.assertEqual(result['buy_total'], 1)
        self.assertEqual(result['sell_total'], 2)
        seller = result['sellers'][0]
        self.assertAlmostEqual(seller['unit_price'], 7/3, places=2)
        self.assertEqual((seller['platinum'], seller['quantity'], seller['per_trade']), (7, 6, 3))
        self.assertEqual(seller['link'], 'https://warframe.market/profile/seller')
        self.assertGreater(seller['updated_at'], 0)
        self.assertEqual(result['variant'], {k: seller[k] for k in result['variant']})
        self.assertEqual((result['checked'], result['ttl'], result['stale']), (10000, 90, False))
        self.loader.assert_called_once_with(core.BASE + '/orders/itemId/mod')
        self.assertEqual(self.catalog.book({'item_id': 'mod'})['sell_total'], 7)
        self.loader.assert_called_once()

    def test_explicit_rank_zero_does_not_include_unknown_rank(self):
        self.loader.return_value['data'] = [offer('sell', 1, 'unknown'), offer('sell', 2, 'zero', rank=0)]
        result = self.catalog.book({'item_id': 'mod', 'rank': 0})
        self.assertEqual([x['name'] for x in result['sellers']], ['zero'])

    def test_distinguishes_empty_stale_and_unavailable_books(self):
        self.loader.side_effect = OSError('offline')
        with self.assertRaises(OSError):
            self.catalog.book({'item_id': 'mod'})
        self.loader.side_effect = None
        empty = self.catalog.book({'item_id': 'mod'})
        self.assertEqual((empty['sellers'], empty['buyers'], empty['stale']), ([], [], False))
        self.clock += 100
        self.loader.return_value = {'data': None, 'error': {'message': 'failed'}}
        stale = self.catalog.book({'item_id': 'mod'})
        self.assertTrue(stale['stale'])
        self.assertEqual(stale['checked'], empty['checked'])
        # Legacy consumers still require successful current data.
        with self.assertRaises(ValueError):
            self.market.fetch(item_id='mod')

    def test_all_orders_contribute_to_totals_and_best_prices(self):
        self.loader.return_value = {'data': [offer('sell', 50, 'far')] * 4000 + [offer('sell', 1, 'best')]}
        result = self.catalog.book({'item_id': 'mod'})
        self.assertEqual((result['sell_total'], len(result['sellers'])), (4001, 40))
        self.assertEqual(result['sellers'][0]['name'], 'best')

    def test_stale_catalog_blocks_writes_with_fresh_detail_and_prices(self):
        self.engine._catalog_stamp = (int((time.time() - core.CATALOG_TTL - 60) * 1e9), 1, 1)
        result = self.catalog.book({'item_id': 'mod'})
        self.assertTrue(result['item']['stale'])
        self.assertFalse(result['stale'])
        self.assertTrue(result['item']['tradable'])

    def test_unsuccessful_forced_refresh_retries_even_during_previous_ttl(self):
        args = {'item_id': 'mod'}
        self.catalog.book(args)
        self.network.side_effect = RuntimeError('offline')
        self.loader.side_effect = RuntimeError('offline')
        for options in ({'force': True}, {}):
            result = self.catalog.book({**args, **options})
            self.assertTrue(result['stale'] and result['item']['stale'])
        self.assertEqual(self.network.call_count, 3)
        self.assertEqual(self.loader.call_count, 3)
        self.network.side_effect = None
        self.loader.side_effect = None
        result = self.catalog.book(args)
        self.assertFalse(result['stale'] or result['item']['stale'])

    def test_expired_details_remain_read_only_when_refresh_fails(self):
        self.catalog.resolve({'item_id': 'mod'})
        path = self.directory / core.DETAIL_CACHE_FILE
        old = json.loads(path.read_text(encoding='utf-8'))
        old['fixture_mod']['timestamp'] -= core.DETAILS_TTL + 30
        path.write_text(json.dumps(old), encoding='utf-8')
        self.network.side_effect = RuntimeError('offline')
        result = self.catalog.book({'item_id': 'mod', 'rank': 5})
        self.assertTrue(result['item']['stale'])
        self.assertEqual(result['item']['detail_checked'], old['fixture_mod']['timestamp'])
        self.assertFalse(result['stale'])

    def test_concurrent_views_of_one_item_have_one_network_read(self):
        entered, release = threading.Event(), threading.Event()

        def loader(url):
            entered.set()
            self.assertTrue(release.wait(2))
            return {'data': []}

        self.loader.side_effect = loader
        with ThreadPoolExecutor(2) as pool:
            future = pool.submit(self.market.fetch, item_id='mod', rank=3)
            self.assertTrue(entered.wait(2))
            other = pool.submit(self.market.fetch, item_id='mod', rank=1)
            release.set()
            self.assertEqual(future.result(timeout=3)['checked'], other.result(timeout=3)['checked'])
        self.loader.assert_called_once()


if __name__ == '__main__':
    unittest.main()
