"""Offline: real accepted-import and session entry points, synthetic inventory-shaped data only."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import electron_bridge as bridge
from features.sessions_events.book import SessionBook
from features.sessions_events.stock_changes import LIMIT, StockChanges
from inventory_provider import InventorySourceError
from trade_analytics import CostBasis
from trade_center import TradeJournal


SUIT_A = '60ac0129b3c721cbe4789781'
SUIT_B = '65af613ab2da88965a3ef34c'
REF = '/Lotus/Types/Items/MiscItems/Test'
MOD = '/Lotus/Upgrades/Mods/Test'
BASE = 1610000000


def stack(n, ref=REF):
    return {'ItemType': ref, 'ItemCount': n}


def root(t, n, suit=SUIT_A, **overrides):
    return {'PlayerLevel': 14, 'RegularCredits': 2300,
            'LastInventorySync': {'$oid': f'{BASE+t:08x}' + 'a0120bfecc339953'},
            'Suits': [{'ItemType': '/Lotus/Powersuits/Example', 'ItemId': {'$oid': suit}}],
            'MiscItems': [stack(n)], 'Recipes': [], 'Upgrades': [], 'RawUpgrades': [], **overrides}


class AcceptedChanges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        e = self.e = bridge.Engine.__new__(bridge.Engine)
        e.lock, e._sales_lock = threading.RLock(), threading.RLock()
        e.snapshot, e.items, e.metadata, e._sales_changed_at = None, [], {}, 0
        e._inventory_result = Mock(side_effect=lambda args: {})
        e._clear_plan = Mock()
        e._bind_catalog = Mock()
        self.path = self.dir/'observations.sqlite'
        e.stock_changes = StockChanges(self.path)
        e.sessions = SessionBook(self.dir/'sessions.json', TradeJournal(self.dir/'trade.json'),
                                 CostBasis(self.dir/'cost.json'))
        self.saved = self.enterContext(patch('electron_bridge.save_last_snapshot'))
        self.sent = self.enterContext(patch('electron_bridge.send'))
        self.http = self.enterContext(patch('core.request_json', side_effect=AssertionError('unexpected network call')))
        self.helper = self.enterContext(patch('electron_bridge.acquire_with_helper', side_effect=AssertionError('unexpected helper launch')))

    def tearDown(self):
        self.http.assert_not_called()
        self.helper.assert_not_called()

    def accept(self, data):
        file = self.dir/'inventory.json'
        file.write_text(json.dumps(data), encoding='utf8')
        return self.e.import_inventory({'path': str(file)})

    def page(self, offset=0):
        return self.e.sessions_events({'action':'stock_page', 'offset':offset})

    def test_currency_page_isolated_and_not_revenue(self):
        def read(offset=0):
            return self.e.sessions_events(dict(action='balance_page',offset=offset))
        for t in range(12):
            self.accept(root(t,1,RegularCredits=t,FusionPoints=0))
        self.assertEqual(read()['count'],12)
        self.assertEqual(read(10)['rows'][-1], (BASE,0,0,None))
        self.assertEqual(self.e.sessions.journal.entries,[])
        self.accept(root(15,1,SUIT_B))
        self.assertEqual(read()['rows'],[])
        self.accept(root(16,1,SUIT_A))
        self.assertEqual(read()['count'],13)
        with self.assertRaises(ValueError):
            read(-10)

    def test_import_replay_restart_rollback_and_manual_source_not_loot_or_sale(self):
        session = self.e.sessions.handle({'action':'start'})['current']
        before = self.e.sessions.handle({'action':'journal'})['current']
        self.assertEqual(self.page()['status'], 'waiting')
        self.assertFalse(self.path.exists())  # opening the tab creates no DB
        with patch.object(Path, 'read_bytes', autospec=True, side_effect=Path.read_bytes) as reads:
            self.accept(root(1, 200))
            self.assertEqual(self.page()['status'], 'baseline')
            self.assertEqual(self.page()['count'], 0)
            self.accept(root(2, 204))
            self.assertEqual(reads.call_count, 2)  # imports alone read the fixture, once each
        self.e.metadata = {REF.lower(): {'name_ru':'Тестовый ресурс'}}
        row = self.page()['rows'][0]
        self.assertEqual((row['quantity'], row['name'], row['tag']), (4,'Тестовый ресурс','unknown'))
        self.assertEqual(self.sent.call_count, 2)
        self.e.stock_changes = StockChanges(self.path)
        with patch('features.sessions_events.stock_changes.projection', side_effect=AssertionError('duplicate compared')):
            self.accept(root(2, 204))
            self.accept(root(1, 200))
            self.accept(root(2, 205))
        self.assertEqual((self.page()['count'], self.page()['qty']), (1, 4))
        self.accept(root(3, 206))  # compared to 204, not a rollback or same-second revision
        self.assertEqual(self.page()['qty'], 6)
        for tag in ('trade', 'craft', 'recorded', 'farm'):
            new = self.e.sessions_events({'action':'stock_tag', 'id':row['id'], 'before':row['tag'], 'tag':tag,'offset':0})
            row = next(r for r in new['rows'] if r['id']==row['id'])
        after = self.e.sessions.handle({'action':'journal'})['current']
        self.assertEqual(before['id'], session['id'])
        self.assertEqual((after['reward_count'], after['pending_count'], after['stats']['confirmed_revenue']),
                         (before['reward_count'], before['pending_count'], before['stats']['confirmed_revenue']))
        self.assertEqual(self.e.sessions.journal.entries, [])
        self.assertNotIn(SUIT_A.encode(), self.path.read_bytes())

    def test_same_warframe_type_different_instances_never_mix_and_invalid_data_preserves_baseline(self):
        self.accept(root(1, 4))
        self.accept(root(2, 80, SUIT_B))  # same item types, different account
        self.assertEqual((self.page()['status'], self.page()['qty']), ('scope_changed', 0))
        result = self.e.sessions_events({'action':'stock_reset','ticket':self.page()['reset_ticket'],'confirmed':True})
        self.assertEqual((result['status'],result['qty']), ('baseline',0))
        self.accept(root(3, 80, SUIT_B, Suits=[]))
        self.assertEqual((self.page()['status'], self.page()['rows']), ('unscoped', []))
        self.accept(root(4, 83, SUIT_B))
        self.assertEqual(self.page()['qty'], 3)
        pkt = self.sent.call_count
        with self.assertRaises(InventorySourceError):
            self.accept(root(5, 'invalid', SUIT_B))
        self.assertEqual(self.sent.call_count,pkt)
        bad = root(6, 81, SUIT_B); bad.pop('Upgrades')
        self.accept(bad)
        self.assertEqual(self.page()['status'], 'preview')
        self.accept(root(7, 85, SUIT_B))
        self.assertEqual(self.page()['qty'], 5)
        self.saved.side_effect = OSError('synthetic save failure')
        with self.assertRaises(OSError):
            self.accept(root(8, 999, SUIT_B))
        self.assertEqual(self.page()['qty'], 5)

    def test_ambiguous_scope_retains_history_until_explicit_reset_and_recovery(self):
        self.accept(root(1, 1))
        self.accept(root(2, 4))
        self.accept(root(3, 900, SUIT_B))
        pending = self.page()
        self.assertEqual(pending['status'], 'scope_changed')
        self.assertTrue(pending['reset_ticket'])
        with self.assertRaisesRegex(ValueError, 'не подтверждён'):
            self.e.sessions_events({'action':'stock_reset','ticket':pending['reset_ticket'],'confirmed':False})
        # A restart has no scope proof but must not delete the previous persisted observations.
        self.e.stock_changes = StockChanges(self.path)
        self.assertEqual((self.page()['status'],self.page()['qty']),('saved',3))
        self.accept(root(4, 9))
        self.assertEqual(self.page()['qty'],8)
        # Repeated changes invalidate older tickets. Only the exact accepted revision can reset.
        self.accept(root(5, 800, SUIT_B))
        stale = self.page()['reset_ticket']
        self.accept(root(6, 801, SUIT_B))
        with self.assertRaisesRegex(ValueError, 'не подтверждён'):
            self.e.sessions_events({'action':'stock_reset','ticket':stale,'confirmed':True})
        new = self.e.sessions_events({'action':'stock_reset','ticket':self.page()['reset_ticket'],'confirmed':True})
        self.assertEqual((new['status'],new['qty']),('baseline',0))
        self.accept(root(7, 805, SUIT_B))
        self.assertEqual(self.page()['qty'],4)

    def test_optional_observation_error_never_invalidates_accepted_inventory(self):
        self.accept(root(1, 3))
        with patch.object(self.e.stock_changes, '_open', side_effect=RuntimeError('synthetic store failure')):
            self.accept(root(2, 5))
        self.assertEqual(self.e.snapshot.game_sync, BASE+2)
        self.assertEqual(self.sent.call_count,2)
        self.assertEqual(self.page()['status'],'error')
        self.accept(root(3, 6))
        self.assertEqual(self.page()['qty'],3)

    def test_equipment_transfer_rank_variant_and_ambiguous_copy(self):
        uid = '62af012ab2d333665a3ed34f'
        def mod(rank):
            return {'ItemType': MOD, 'UpgradeFingerprint': {'lvl': rank}, 'ItemId':{'$oid':uid}}
        self.accept(root(1, 1, RawUpgrades=[stack(1,MOD)]))
        # Moving an unranked stack into an equipped instance doesn't increase ownership.
        self.accept(root(2, 1, Upgrades=[mod(0)], Suits=[{**root(2,1)['Suits'][0],
                                                         'Configs':[{'Upgrades':[{'$oid':uid}]}]}]))
        self.assertEqual(self.page()['count'], 0)
        self.accept(root(3, 1, Upgrades=[mod(2)]))
        row = self.page()['rows'][0]
        self.assertEqual((row['rank'],row['quantity'],row['tag']), (2,1,'unknown'))
        self.accept(root(4, 1, Upgrades=[mod(None)]))
        self.accept(root(5, 1, Upgrades=[mod(3)]))
        self.assertEqual(self.page()['count'], 1)  # resolving an unknown rank isn't loot

    def test_history_bound_pages_aggregates_equipment_anchors_and_ipc(self):
        self.accept(root(1, 0))
        self.accept(root(2,0,MiscItems=[stack(2,REF+str(i)) for i in range(500)]))
        page = self.page()
        self.assertEqual((page['n'],page['qty'],page['count'],len(page['rows'])), (500,1000,LIMIT,10))
        self.assertLess(len(json.dumps(page).encode()), 8500)
        self.assertEqual(len(self.page(120)['rows']),8)
        row = page['rows'][0]
        self.accept(root(3, 1, SUIT_B))  # stale UI from previous account cannot change a different row
        self.e.sessions_events({'action':'stock_reset','ticket':self.page()['reset_ticket'],'confirmed':True})
        with self.assertRaisesRegex(ValueError, 'изменилась'):
            self.e.sessions_events({'action':'stock_tag','id':row['id'],'before':'unknown','tag':'craft','offset':0})
