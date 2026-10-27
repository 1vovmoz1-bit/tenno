import unittest
import time
import tempfile
from pathlib import Path
from unittest.mock import patch
from core import (Item, attach_catalog, read_snapshot, apply_item_detail,
                  fetch_item_detail, load_detail_cache)
from planner import eligible, make_draft, validate_batch, proposals, suggest_price, clean_export, conflicts_with_visible_sell_orders

class BatchTests(unittest.TestCase):
    def setUp(self):
        self.plate=Item('1','MiscItems','/Lotus/Fake/Part',3)
        catalog=[{'gameRef':'/Lotus/Fake/Part','slug':'test_part','id':'market-ID','tradable':True,
                  'i18n':{'ru':{'name':'Тестовая деталь'}}}]
        attach_catalog([self.plate],catalog)
        self.plate.best_sell=24.0
        self.plate.best_buy=15.0
        self.plate.price_checked=time.time()

    def test_market_id_and_tradable_required(self):
        self.assertTrue(eligible(self.plate)[0])
        self.plate.tradable=False
        self.assertFalse(eligible(self.plate)[0])
        self.assertEqual(proposals([self.plate],'snap'),[])

    def test_missing_status_needs_manual_check(self):
        self.plate.tradable=None
        self.assertFalse(eligible(self.plate)[0])
        self.assertTrue(eligible(self.plate,manual_check=True)[0])
        self.assertFalse(eligible(self.plate,manual_check=False)[0])

    def test_rank_variant_rejected(self):
        self.plate.variant_unhandled=True
        self.assertFalse(eligible(self.plate)[0])
        self.plate.variant_unhandled=False
        self.plate.rank=0
        self.assertFalse(eligible(self.plate)[0])

    def test_price_is_ask_not_guaranteed(self):
        self.assertEqual(suggest_price(self.plate),24)
        self.assertEqual(suggest_price(self.plate,True),23)
        self.plate.sell_per_trade=6
        self.assertIsNone(suggest_price(self.plate))

    def test_draft_confirmation_checks_inventory(self):
        d=make_draft(self.plate,'snap',platinum=22,quantity=2)
        self.assertEqual(d.expected_total,44)
        self.assertEqual(validate_batch([d],{'1':self.plate},'snap'),[])
        self.plate.quantity=1
        self.assertTrue(any('только 1' in x for x in validate_batch([d],{'1':self.plate},'snap')))

    def test_stale_and_snapshot_changed(self):
        d=make_draft(self.plate,'snap')
        errs=validate_batch([d],{'1':self.plate},'different')
        self.assertTrue(any('изменился' in x for x in errs))
        errs=validate_batch([d],{'1':self.plate},'snap',now=time.time()+60*16)
        self.assertTrue(any('устарело' in x for x in errs))

    def test_no_sensitive_fields_in_export(self):
        d=make_draft(self.plate,'snap')
        out=clean_export(d)
        self.assertNotIn('game_ref',out)
        self.assertNotIn('market_id',out)
        self.assertTrue(out['url'].startswith('https://warframe.market/items/'))

    def test_known_nontrade_scene(self):
        self.plate.slug='saturn_six_scene'
        self.assertFalse(eligible(self.plate)[0])

    def test_existing_orders_detected(self):
        d=make_draft(self.plate,'snap')
        orders=[{'itemId':'market-ID','type':'sell','visible':True}]
        self.assertEqual(conflicts_with_visible_sell_orders([d],orders),[d.name])
        self.assertEqual(conflicts_with_visible_sell_orders([d],[{'itemId':'market-ID','type':'buy'}]),[])

    def test_duplicate_item_same_rank_blocked(self):
        d=make_draft(self.plate,'snap')
        other=Item('2','Recipes','/Lotus/Fake/Other',1)
        attach_catalog([other],[{'gameRef':other.game_ref,'slug':'same_market','id':'market-ID','tradable':True,
                               'i18n':{'en':{'name':'Other record'}}}])
        other.best_sell=22
        other.price_checked=time.time()
        d2=make_draft(other,'snap')
        self.assertTrue(any('тот же предмет' in e for e in validate_batch([d,d2],{'1':self.plate,'2':other},'snap')))

    def test_auto_sorted_by_ask(self):
        a=proposals([self.plate],'snap')
        self.assertEqual(len(a),1)
        self.assertFalse(a[0].approved)


class TradeabilityDetailsTests(unittest.TestCase):
    def setUp(self):
        self.it = Item('id', 'MiscItems', '/Lotus/Fake/Part', 2)
        self.it.slug = 'fake_part'
        self.it.market_id = 'market-id'

    def test_catalog_without_flag_does_not_invent_status(self):
        with tempfile.TemporaryDirectory() as td:
            with patch('core.CACHE_DIR', Path(td)):
                attach_catalog([self.it], [{
                    'gameRef':'/Lotus/Fake/Part','id':'market-id','slug':'fake_part',
                    'i18n':{'en':{'name':'Test Part'}}}])
                self.assertIsNone(self.it.tradable)

    def test_true_and_false_in_detail(self):
        self.assertTrue(apply_item_detail(self.it, {'slug':'fake_part','tradable':True}))
        self.assertIs(self.it.tradable, True)
        self.assertTrue(apply_item_detail(self.it, {'slug':'fake_part','tradable':False}))
        self.assertIs(self.it.tradable, False)

    def test_missing_boolean_remains_unknown(self):
        self.assertFalse(apply_item_detail(self.it, {'slug':'fake_part','tradable':'false'}))
        self.assertIsNone(self.it.tradable)

    def test_conflicting_id_refused(self):
        self.assertFalse(apply_item_detail(self.it, {
            'slug':'fake_part','id':'different-market-id','tradable':True}))
        self.assertIsNone(self.it.tradable)

    def test_detailed_request_and_cache_reuse(self):
        with tempfile.TemporaryDirectory() as td:
            with patch('core.CACHE_DIR',Path(td)), patch('core.request_json') as request:
                request.return_value = {'apiVersion':'0.25.0','data':{
                    'slug':'fake_part','id':'market-id','tradable':False,
                    'maxAmberStars':3}}
                cache={}
                self.assertTrue(fetch_item_detail(self.it,cache))
                self.assertIs(self.it.tradable,False)
                self.assertTrue(self.it.variant_unhandled)
                request.assert_called_once_with('https://api.warframe.market/v2/items/fake_part')
                self.assertEqual(load_detail_cache()['fake_part']['detail']['tradable'],False)
                second=Item('again','MiscItems','/Lotus/Fake/Part',1,slug='fake_part',market_id='market-id')
                self.assertTrue(fetch_item_detail(second,load_detail_cache()))
                request.assert_called_once()
                self.assertIs(second.tradable,False)

    def test_stale_cache_is_not_used(self):
        with tempfile.TemporaryDirectory() as td:
            with patch('core.CACHE_DIR',Path(td)), patch('core.request_json') as request:
                request.return_value={'data':{'slug':'fake_part','tradable':True}}
                old={'fake_part':{'timestamp': time.time()-90000,
                     'detail':{'slug':'fake_part','tradable':False}}}
                self.assertTrue(fetch_item_detail(self.it,old))
                self.assertIs(self.it.tradable,True)
                request.assert_called_once()

    def test_cached_detail_restored_after_catalog_load(self):
        with tempfile.TemporaryDirectory() as td:
            with patch('core.CACHE_DIR',Path(td)), patch('core.request_json') as request:
                request.return_value={'data':{'slug':'fake_part','tradable':True}}
                fetch_item_detail(self.it,{})
                clone=Item('again','MiscItems','/Lotus/Fake/Part',1)
                attach_catalog([clone],[{'gameRef':'/Lotus/Fake/Part',
                                       'slug':'fake_part','id':'market-id'}])
                self.assertIs(clone.tradable,True)
                request.assert_called_once()

class EquippedModsTests(unittest.TestCase):
    """Fixture uses invented item IDs and tests every stored loadout, not just active one."""
    def test_block_equipped_instances_keep_free_duplicate_and_unranked_stack(self):
        import json, tempfile
        from pathlib import Path
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from core import KEY, IV
        fixtures = {
            'MiscItems': [],
            'Upgrades': [
                {'ItemId': {'$oid': 'installed-aaa'}, 'ItemType': '/Lotus/Mods/Test', 'UpgradeFingerprint': '{"lvl":3}'},
                {'ItemId': {'$oid': 'free-bbb'}, 'ItemType': '/Lotus/Mods/Test', 'UpgradeFingerprint': '{"lvl":3}'},
                {'ItemId': {'$oid': 'installed-ccc'}, 'ItemType': '/Lotus/Mods/Other', 'UpgradeFingerprint': '{"lvl":2}'},
                {'ItemType': '/Lotus/Mods/NoID', 'UpgradeFingerprint': '{"lvl":1}'},
            ],
            'RawUpgrades': [{'ItemType': '/Lotus/Mods/Stacked', 'ItemCount': 5}],
            'LongGuns': [{'Configs': [{'Upgrades': ['installed-aaa']}, {'Upgrades': ['installed-ccc']}]}],
            'Suits': [{'Configs': [{'Upgrades': ['installed-aaa']}]}],
        }
        raw = json.dumps(fixtures).encode('utf-8')
        pad = 16 - len(raw) % 16
        encryptor = Cipher(algorithms.AES(KEY), modes.CBC(IV)).encryptor()
        encrypted = encryptor.update(raw + bytes([pad]) * pad) + encryptor.finalize()
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'dummy.dat'; path.write_bytes(encrypted)
            snap = read_snapshot(path)
        by_ref={it.game_ref:it for it in snap.items}
        self.assertEqual(snap.protected_mods,2)
        self.assertEqual(snap.mod_instances_without_id,1)
        self.assertEqual(by_ref['/Lotus/Mods/Test'].quantity,1)
        self.assertEqual(by_ref['/Lotus/Mods/Test'].equipped_quantity,1)
        self.assertEqual(by_ref['/Lotus/Mods/Other'].quantity,0)
        self.assertEqual(by_ref['/Lotus/Mods/Other'].equipped_quantity,1)
        self.assertEqual(by_ref['/Lotus/Mods/NoID'].quantity,0)
        self.assertEqual(by_ref['/Lotus/Mods/Stacked'].quantity,5)

    def test_catalog_known_equipped_copy_not_eligible_even_with_market_price(self):
        it=Item('mod','Upgrades','/Lotus/Mods/Test',0,equipped_quantity=1,rank=4)
        attach_catalog([it],[{'gameRef':'/Lotus/Mods/Test','slug':'test_mod','id':'market-mod',
                              'tradable':True,'maxRank':5}])
        it.best_sell=30
        it.price_checked=time.time()
        self.assertFalse(eligible(it)[0])
        self.assertEqual(proposals([it], 'snap'),[])

if __name__ == '__main__':
    unittest.main()

class CategoryTests(unittest.TestCase):
    def test_categories_separate_requiem_and_fold_scenes_ayatan_into_misc(self):
        from categories import item_category, filter_by_category, CATEGORY_NAMES
        examples={
            'mods': Item('m','Upgrades','/Lotus/Upgrades/Mods/Rifle/Test',0,equipped_quantity=1,rank=4),
            'arcanes': Item('a','RawUpgrades','/Lotus/Upgrades/CosmeticEnhancers/Offensive/Test',3),
            'relics': Item('r','MiscItems','/Lotus/Types/Game/Projections/LithX',2),
            'prime': Item('p','Recipes','/Lotus/Types/Recipes/WarframeRecipes/TestBP',1),
            'misc': Item('x','MiscItems','/Lotus/Types/Items/MiscItems/AlloyPlate',400),
            'requiem': Item('r1','RawUpgrades','/Lotus/Upgrades/Mods/Immortal/ImmortalThreeMod',1),
        }
        for category,it in examples.items():
            with self.subTest(category=category):
                self.assertEqual(item_category(it),category)
                self.assertEqual(filter_by_category(list(examples.values()),category),[it])
        scene=Item('s','MiscItems','/Lotus/Types/Items/PhotoBooth/Arena',1)
        ayatan=Item('ay','FusionTreasures','/Lotus/Types/Items/FusionTreasures/OroFuse',1)
        self.assertEqual(item_category(scene),'misc')
        self.assertEqual(item_category(ayatan),'misc')
        self.assertEqual(item_category(Item('g','RawUpgrades','/Lotus/Upgrades/Grimoire/KhraAuraMod',1)),'mods')
        self.assertEqual(item_category(Item('ant','RawUpgrades','/Lotus/Upgrades/Mods/Immortal/AntivirusFiveMod',1)),'mods')
        self.assertEqual(len(filter_by_category(list(examples.values()),'all')),len(examples))
        self.assertEqual({k for k,_ in CATEGORY_NAMES},{'all',*examples})

    def test_categories_do_not_change_equipped_mod_count_or_trade_eligibility(self):
        from categories import item_category
        mod=Item('mod','Upgrades','/Lotus/Upgrades/Mods/Pistol/Damage',0,equipped_quantity=2,rank=5)
        mod.slug='damage'; mod.market_id='id'; mod.tradable=True
        self.assertEqual(item_category(mod),'mods')
        self.assertEqual(mod.equipped_quantity,2)
        self.assertFalse(eligible(mod)[0])

    def test_catalog_prime_name_fallback(self):
        from categories import item_category
        item=Item('c','MiscItems','/Lotus/Weapons/Part/Unknown',1,slug='example_prime_chassis',name='Каркас Прайм')
        self.assertEqual(item_category(item),'prime')

    def test_real_inventory_partitions_without_losing_items(self):
        from categories import CATEGORY_NAMES, filter_by_category
        from pathlib import Path
        path=Path('/mnt/data/lastData.dat')
        if not path.exists():
            self.skipTest('User sample is not part of distributed test archive')
        snapshot=read_snapshot(path)
        keys=[it.key for cat,_ in CATEGORY_NAMES if cat!='all' for it in filter_by_category(snapshot.items,cat)]
        self.assertEqual(len(keys),len(snapshot.items))
        self.assertEqual(len(set(keys)),len(keys))


class RequiemAndOrderTests(unittest.TestCase):
    def setUp(self):
        self.requiem = Item('full','RawUpgrades',
            '/Lotus/Upgrades/Mods/Immortal/ImmortalFiveMod',4,rank=0,charges=3)
        with tempfile.TemporaryDirectory() as td:
            with patch('core.CACHE_DIR', Path(td)):
                attach_catalog([self.requiem],[{'gameRef':self.requiem.game_ref,
                    'slug':'test_requiem','id':'requiem-id',
                    'i18n':{'ru':{'name':'Мод Реквиема'}}}])
        apply_item_detail(self.requiem,{'slug':'test_requiem','id':'requiem-id',
                    'tradable':True,'maxCharges':3})
        self.requiem.best_sell=16
        self.requiem.price_checked=time.time()

    def test_unspent_requiem_charged_listing_allowed_only_with_verified_detail(self):
        self.assertFalse(self.requiem.variant_unhandled)
        self.assertTrue(eligible(self.requiem)[0])
        d=make_draft(self.requiem,'snapshot')
        self.assertEqual(d.rank, 0)  # Inventory rank is retained; WFM fields remain capability-gated.
        self.assertEqual(validate_batch([d],{self.requiem.key:self.requiem},'snapshot'),[])
        self.requiem.max_charges=None
        # maxCharges is an optional metadata field: full 3/3 RawUpgrades is known.
        self.assertTrue(eligible(self.requiem)[0])

    def test_used_requiem_with_verified_rank_preserves_actual_charges(self):
        used=Item('partly','Upgrades',self.requiem.game_ref,1,rank=1,charges=2)
        used.slug=self.requiem.slug
        used.market_id=self.requiem.market_id
        used.tradable=True
        apply_item_detail(used,{'slug':used.slug,'id':used.market_id,
                                'tradable':True,'maxCharges':3})
        self.assertFalse(used.variant_unhandled)
        self.assertTrue(eligible(used)[0])
        from wfm_trade import order_body
        draft=make_draft(used,'snapshot',platinum=8,manual_price=True)
        self.assertEqual(order_body(draft,used)['charges'],2)

    def test_top_orders_uses_requiem_charges_not_rank(self):
        with patch('core.request_json',return_value={'data':{'sell':[{'platinum':18,'perTrade':1}], 'buy':[]}}) as request:
            from core import fetch_top_orders
            fetch_top_orders(self.requiem)
            request.assert_called_once_with('https://api.warframe.market/v2/orders/item/test_requiem/top?charges=3')

    def test_full_visible_orders_online_and_correct_variant(self):
        from core import filter_live_orders, fetch_item_orders
        orders=[
            {'type':'sell','platinum':18,'quantity':1,'charges':3,
             'user':{'status':'online','ingameName':'online18'}},
            {'type':'sell','platinum':15,'quantity':1,'charges':3,
             'user':{'status':'ingame','ingameName':'ingame15'}},
            {'type':'sell','platinum':10,'quantity':1,'charges':3,
             'user':{'status':'offline','ingameName':'offline10'}},
            {'type':'sell','platinum':12,'quantity':1,'charges':1,
             'user':{'status':'online','ingameName':'used12'}},
            {'type':'buy','platinum':11,'quantity':1,'charges':3,
             'user':{'status':'online','ingameName':'buyer11'}},
        ]
        actual=filter_live_orders(orders,self.requiem,'sell')
        self.assertEqual([x['platinum'] for x in actual],[15,18])
        actual_buy=filter_live_orders(orders,self.requiem,'buy')
        self.assertEqual([x['platinum'] for x in actual_buy],[11])
        with patch('core.request_json',side_effect=[
            {'data':orders}, {'data':{'sell':[], 'buy':[]}}
        ]) as request:
            self.assertEqual(fetch_item_orders(self.requiem),orders)
            self.assertEqual(request.call_count, 2)
            self.assertEqual(request.call_args_list[0].args[0],
                'https://api.warframe.market/v2/orders/item/test_requiem')
            self.assertEqual(request.call_args_list[1].args[0],
                'https://api.warframe.market/v2/orders/item/test_requiem/top?charges=3')

    def test_real_snapshot_requiem_includes_wildcard_and_excludes_antivirus(self):
        from categories import item_category
        path=Path('/mnt/data/lastData.dat')
        if not path.exists():
            self.skipTest('No user sample in ZIP')
        sn=read_snapshot(path)
        found=[i for i in sn.items if item_category(i)=='requiem']
        self.assertTrue(found)
        self.assertTrue(any('Wildcard' in i.game_ref for i in found))
        self.assertTrue(any(i.source=='Upgrades' and i.charges is None for i in found))
        self.assertTrue(all('Antivirus' not in i.game_ref for i in found))
        self.assertTrue(all(i.charges == 3 for i in found if i.source=='RawUpgrades'))
