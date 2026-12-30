import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from unittest.mock import Mock, patch

from core import snapshot_from_root
from electron_bridge import Engine
from inventory_prices import InventoryPriceCache
from prime_sets import PrimeSetCatalog
from sales_planner import ReserveBook


class BuildReserve(unittest.TestCase):
    def setUp(self):
        cache = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch('electron_bridge.CACHE_DIR', cache))
        self.send = self.enterContext(patch('electron_bridge.send'))
        self.path = cache / 'sale_reserves_v1.json'
        engine = self.engine = Engine.__new__(Engine)
        engine.lock = RLock()
        engine.trade = Mock(spec=['order_lock', 'connected', 'my_orders', 'session_revision'])
        engine.trade.connected = True
        engine.trade.session_revision = 1
        engine.trade.order_lock.return_value = RLock()
        engine.trade.my_orders.return_value = []
        engine._prime_sets = PrimeSetCatalog(cache / 'sets.json')
        engine.price_cache = InventoryPriceCache(cache / 'prices.json')
        engine._inspected_set = None
        engine.catalog, engine.metadata = [], {}
        self.enterContext(patch('electron_bridge.load_detail_cache', return_value={}))
        engine._restored_inventory = engine._sales_dirty = False
        engine._sales_changed_at = 0
        self.ref = '/Lotus/Upgrades/Mods/Warframe/AvatarHealthMaxMod'
        engine.snapshot = snapshot_from_root(dict(LastInventorySync=f'{int(time.time()):08x}'+'0'*16,
            MiscItems=[], RawUpgrades=[dict(ItemType=self.ref, ItemCount=3)],
            Upgrades=[dict(ItemType=self.ref, ItemId='copy1', UpgradeFingerprint={'lvl': 4})]),
            fingerprint='current')
        engine.items = engine.snapshot.items
        for item in engine.items:
            item.market_id, item.slug, item.tradable, item.max_rank = 'wfm-mod', 'test_mod', True, 5
        self.need = dict(id=self.ref, rank=4, quantity=1)
        engine.metadata[self.ref.lower()] = dict(uniqueName=self.ref, name='Vitality', category='Mods',
            type='Warframe Mod', compatName='WARFRAME', baseDrain=2, fusionLimit=5, polarity='vazarin')
        self.frames = ['/Lotus/Powersuits/'+name for name in ('Volt/Volt','Mag/Mag','Excalibur/Excalibur')]
        for ref in self.frames:
            engine.metadata[ref.lower()] = dict(uniqueName=ref, name=ref.split('/')[-1], category='Warframes',
                                                type='Warframe', productCategory='Suits')

    def offer(self, *rows):
        ranks = [row['rank'] for row in rows for _ in range(row['quantity'])]
        gear = [dict(id=ref, capacity=30, slots=[dict(id=self.ref, rank=rank, polarity='none')])
                for ref, rank in zip(self.frames, ranks)]
        return self.engine.dispatch('craft_reserve_preview', dict(fingerprint='current', build=list(rows),
                                    loadout=dict(name='Резерв', equipment=gear)))

    def test_no_reserve_without_valid_loadout(self):
        for loadout in (None, dict(name='Подмена',equipment=[dict(id=self.ref,capacity=30,slots=[])]),
                        dict(name='Пусто',equipment=[dict(id=self.frames[0],capacity=30,slots=[])])):
            with self.assertRaises(ValueError):
                self.engine.dispatch('craft_reserve_preview', dict(fingerprint='current',
                                     build=[self.need],loadout=loadout))
        self.engine.trade.my_orders.assert_not_called()

    def test_preview_cancel_and_confirm_only_specific_rank(self):
        ticket = self.offer(self.need)['ticket']
        self.assertFalse(self.path.exists())
        with self.assertRaises(ValueError):
            self.engine.dispatch('craft_reserve_confirm', dict(ticket=ticket, confirmed=False))
        self.assertFalse(self.path.exists())
        self.send.assert_not_called()
        offer = self.offer(self.need)
        self.assertEqual(offer['rows'][0]['rank'], 4)
        with self.assertRaises(ValueError):
            self.engine.dispatch('craft_reserve_confirm', dict(ticket=ticket, confirmed=True))
        args = dict(ticket=offer['ticket'], confirmed=True)
        self.engine.dispatch('craft_reserve_confirm', args)
        key = next(x.key for x in self.engine.items if x.rank == 4)
        self.assertEqual(ReserveBook(self.path).items, {key:dict(manual=0, craft=1, mastery=0, keep_last=False)})
        self.send.assert_called_once_with({'event':'inventory_changed'})
        with self.assertRaises(ValueError):
            self.engine.dispatch('craft_reserve_confirm', args)

    def test_stale_or_ambiguous_needs_are_blocked(self):
        for row in [dict(rank=True), dict(rank=2), dict(quantity=2), dict(quantity=0),
                    dict(id='/Lotus/Unknown'), dict(key='fake'), dict(rank=None)]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.offer({**self.need, **row})
        with self.assertRaises(ValueError):
            self.offer(self.need, self.need)
        self.engine._sales_dirty = True
        with self.assertRaises(ValueError):
            self.offer(self.need)
        self.assertFalse(self.path.exists())

    def test_build_only_reserves_the_increment_from_free_stock(self):
        item = next(i for i in self.engine.items if i.rank == 0)
        rule = dict(key=item.key, manual=2, craft=0, mastery=0, keep_last=False)
        book = ReserveBook(self.path)
        book.change({'item': rule}, self.engine.items, [])
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'свободных'):
            self.offer(dict(id=self.ref, rank=0, quantity=2))
        self.assertEqual(self.path.read_bytes(), before)
        # One existing craft and one free copy can raise the target to two.
        book.change({'item': dict(rule, manual=1, craft=1)}, self.engine.items, [])
        ok = self.offer(dict(id=self.ref, rank=0, quantity=2))
        self.engine.dispatch('craft_reserve_confirm', dict(ticket=ok['ticket'], confirmed=True))
        self.assertEqual(ReserveBook(self.path).items[item.key]['craft'], 2)

    def test_new_sell_between_preview_and_confirm_blocks_whole_batch(self):
        rows = [self.need, dict(id=self.ref, rank=0, quantity=2)]
        offer = self.offer(*rows)
        self.engine.trade.my_orders.return_value = [dict(id='sell', itemId='wfm-mod',
                type='sell', visible=False, rank=0, quantity=2)]
        with self.assertRaisesRegex(ValueError, 'свободных'):
            self.engine.dispatch('craft_reserve_confirm', dict(ticket=offer['ticket'], confirmed=True))
        self.assertFalse(self.path.exists())
        self.send.assert_not_called()
        self.assertEqual(self.engine.trade.my_orders.call_count, 2)

    def test_offline_orders_unknown_or_changed_session_cannot_authorize(self):
        self.engine.trade.connected = False
        with self.assertRaisesRegex(ValueError, 'ордера'):
            self.offer(self.need)
        self.engine.trade.my_orders.assert_not_called()
        self.engine.trade.connected = True
        self.engine.trade.my_orders.side_effect = OSError('offline')
        with self.assertRaisesRegex(ValueError, 'ордера'):
            self.offer(self.need)
        self.engine.trade.my_orders.side_effect = None
        self.engine.trade.my_orders.return_value = None
        with self.assertRaisesRegex(ValueError, 'ордера'):
            self.offer(self.need)
        self.engine.trade.my_orders.return_value = []
        offer = self.offer(self.need)
        self.engine.trade.session_revision += 1
        with self.assertRaisesRegex(ValueError, 'ордера'):
            self.engine.dispatch('craft_reserve_confirm', dict(ticket=offer['ticket'], confirmed=True))
        self.assertFalse(self.path.exists())
