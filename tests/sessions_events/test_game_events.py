"""Synthetic EE.log lines, temporary storage, no actual game or WFM."""
from pathlib import Path
import json
import os
import time
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from game_events import GameLog, Kind, Event
from game_runtime import GameRuntime
from tests.trade.test_confirmed_cards import DIALOG, SUCCESS
from tests.inventory.test_inventory_paging import fixture
from tests.inventory.test_inventory_provider050 import full_root
from core import snapshot_from_root
from relic_auto import RelicAutoMonitor
from inventory_provider import load_inventory_file


def verified_root(seconds=-20, owner='507f1f77bcf86cd799439011'):
    root = full_root()
    root['Suits'][0]['ItemId'] = {'$oid':owner}
    root['LastInventorySync'] = {'$oid':f'{int(time.time())+seconds:08x}'+'a1'*8}
    return root


class GameEvents(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name)/'EE.log'
        self.cursor = self.log.with_suffix('.json')
        self.log.write_bytes(b'old\n')
        self.bus = GameLog(self.cursor, path=self.log)
        self.bus.read_events()

    def feed(self, *rows):
        with self.log.open('ab') as f:
            for row in rows:
                f.write((row+'\n').encode())
        return self.bus.read_events()

    def test_restart_duplicate_mission_and_arbitration(self):
        start = '5.00 Game [Info]: OnStateStarted, mission type=MT_DEFENSE'
        events = self.feed('1.0 Net [Info]: Logged in PrivateName',
                           '2.0 Script [Info]: Set squad mission: SolNode999_EliteAlert',start,start)
        self.assertEqual([e.kind for e in events], [Kind.LOGIN,Kind.START])
        self.assertNotIn('PrivateName', self.cursor.read_text())
        self.bus = GameLog(self.cursor,path=self.log)
        self.assertEqual(self.bus.read_events(),[])
        self.assertEqual(self.bus.session, events[-1].session)
        events = self.feed(start,'11.0 Script [Info]: EndOfMatch.lua: Mission Succeeded',
                           '12.0 Sys [Info]: Main Shutdown Initiated.')
        self.assertEqual([e.kind for e in events],[Kind.END, Kind.LOGOUT])
        self.assertEqual(self.bus.history[0]['duration'],6)
        self.assertEqual(self.bus.history[0]['arbitration'],'SolNode999_EliteAlert')
        self.assertIsNone(self.bus.active)

    def test_rotation_truncate_same_size_and_split(self):
        self.log.rename(self.log.with_suffix('.old'))
        self.log.write_bytes(b'1.0 Net [Info]: Logged in A')
        self.assertEqual([e.kind for e in self.bus.read_events()],[Kind.RESET])
        login, = self.feed('')
        self.assertEqual(login.kind,Kind.LOGIN)
        before = self.log.stat()
        self.log.write_bytes(b'1.0 Net [Info]: Logged in B\n')
        os.utime(self.log, ns=(before.st_atime_ns, before.st_mtime_ns))
        reset, second = self.bus.read_events()
        self.assertNotEqual(login.session,second.session)
        self.assertEqual(reset.kind,Kind.RESET)
        self.log.write_bytes(b'')
        self.assertEqual(self.bus.read_events()[0].kind,Kind.RESET)

    def test_trade_and_chat_are_separate(self):
        events = self.feed('1.0 Chat [Info]: ProjectionRewardChoice.lua: Got rewards',
                           '2.0 Script [Info]: Trade.lua: DBG: HudVis 1',
                           'ChatRedux::AddTab: Adding tab with channel name: FBuyer to index 6',
                           '@From Buyer: Хочу купить: Усиление за 12 платины. (warframe.market)',
                           DIALOG, SUCCESS, SUCCESS, '3.0 Script [Info]: Trade.lua: DBG: HudVis 0')
        self.assertEqual([e.kind for e in events],[Kind.TRADE_OPEN,Kind.WHISPER,Kind.TRADE,Kind.TRADE_CLOSE])
        self.assertEqual(events[2].detail.offered,(('Prime Part',2),))
        self.assertEqual(events[2].detail.received_platinum,10)
        self.assertNotIn('Buyer',self.cursor.read_text())

    def test_relic_cycle_and_riven_evidence(self):
        riven = 'ThemedDetailedPurchaseDialog.lua: PopulateInfo->/Lotus/StoreItems/Upgrades/Mods/Randomized/A'
        events = self.feed(*(f'{t}.0 Script [Info]: {msg}' for t,msg in enumerate([
            'ThemedProjectionManager.lua: LoadingCompleteEnd','ProjectionRewardChoice.lua: Got rewards',
            'ProjectionRewardChoice.lua: Relic reward screen shut down',riven,
            'ThemedDetailedPurchaseDialog.lua: DBG: HudVis 1',riven,
            'ThemedDetailedPurchaseDialog.lua: DBG: HudVis 0',
            'OmegaRerollSelection.lua: Diorama setup','Dialog.lua: Dialog::SendResult(1)'])))
        self.assertEqual([e.kind for e in events],[Kind.SELECT,Kind.REWARDS,Kind.CLOSE,Kind.RIVEN,Kind.CLOSE,Kind.REROLL])
        self.assertFalse(any(e.detail for e in events))

    def test_no_idle_capture_or_closed_signal(self):
        monitor = RelicAutoMonitor(Mock(), catalog_getter=Mock(),roi_getter=Mock(),
                                   foreground=lambda:True,event_driven=True,structured_events=True)
        monitor._visual_reward_frame = Mock(return_value=None)
        monitor._stop = Mock()
        monitor._stop.wait.side_effect = [False,False,True]
        monitor.game_signal(True)
        monitor.game_signal(False)
        monitor._run()
        monitor._visual_reward_frame.assert_not_called()
        monitor._stop.wait.side_effect = [False,True]
        monitor.game_signal(True)
        monitor._run()
        monitor._visual_reward_frame.assert_called_once()

    def test_opt_out_and_focus(self):
        e = Mock(tail=self.bus)
        runtime = GameRuntime(e,Mock())
        event = Event(Kind.REROLL,self.bus.session,'1')
        with patch('game_runtime.is_warframe_foreground',return_value=True) as fg:
            runtime.handle(event)
            e.pool.submit.assert_not_called()
            runtime.settings({'reroll':True})
            runtime.handle(event)
            e.pool.submit.assert_not_called()  # No verified Riven screen signature.
            runtime.handle(Event(Kind.SELECT,self.bus.session,'2'))
            e.pool.submit.assert_called_once()
            fg.return_value=False
            runtime.tick()
            self.assertIsNone(runtime.tip)
        with self.assertRaises(ValueError):
            runtime.settings({'reroll':1})
        self.assertTrue(GameLog(self.cursor,path=self.log).options['reroll'])

    def test_inventory_changed_only_coalesce_and_manual_priority(self):
        e = fixture(0)
        e.stopping = threading.Event()
        e.tail = self.bus
        e.pool = Mock()
        source = self.log.with_suffix('.stock')
        source.write_text(json.dumps(verified_root()))
        e.snapshot = load_inventory_file(source, require_verified=True)
        e.items = e.snapshot.items
        now = [0]
        send = Mock()
        runtime = GameRuntime(e,send,lambda:now[0])
        runtime.select(source)
        runtime.request()
        runtime.request()
        runtime.tick()
        e.pool.submit.assert_not_called()
        now[0] = 2
        runtime.tick()
        runtime.tick()
        e.pool.submit.assert_called_once()
        run,*args = e.pool.submit.call_args.args
        with patch('game_runtime.load_inventory_file') as load:
            run(*args)
            load.assert_not_called()
            source.write_bytes(b'changed')
            runtime.request()
            runtime.tick()
            self.assertEqual(e.pool.submit.call_count,1)
            now[0] = 15
            runtime.tick()
            new = snapshot_from_root(verified_root(-10),require_complete=True)
            new.loot_suit_proofs = e.snapshot.loot_suit_proofs
            load.return_value = new
            e._accept_inventory = Mock(return_value={'invalidated':True})
            run(*args)
            self.assertIsNot(new.items[0], e.items[0])
            self.assertEqual(send.call_args.args[0]['changed'],[])
            runtime.select()
            source.write_bytes(b'other')
            run(*args)
            e._accept_inventory.assert_called_once()

    def test_wfinfo_format_and_manual_notes(self):
        events = self.feed('1.0 Script [Info]: Relic rewards initialized',
                           '1.1 Script [Info]: Got rewards',
                           '1.2 Script [Info]: ProjectionRewardChoice.lua: Got rewards')
        self.assertEqual([e.kind for e in events],[Kind.REWARDS])
        self.assertEqual(self.bus.relic_notes({}),[])
        row = dict(key='0'*36, tier='Lith',code='A13',grade='Radiant',action='selected')
        self.bus.relic_notes(row)
        self.assertEqual(len(self.bus.relic_notes(row)),1)
        with self.assertRaises(ValueError):
            self.bus.relic_notes(dict(row,code='unknown'))
        self.bus.relic_notes(dict(row,key='1'*36,action='spent'))
        saved = GameLog(self.cursor,path=self.log).relic_notes({})
        self.assertEqual([r['action'] for r in saved], ['spent','selected'])

    def test_refresh_rejects_bad_json_and_old_snapshot(self):
        import json
        e = fixture(0)
        e.stopping = threading.Event()
        e.tail = self.bus
        source = self.log.with_suffix('.stock')
        source.write_text(json.dumps(verified_root(-20)))
        e.snapshot = load_inventory_file(source, require_verified=True)
        e.items = e.snapshot.items
        e._accept_inventory = Mock()
        runtime = GameRuntime(e,Mock())
        runtime.select(source)
        previous = runtime.version
        for data in (b'{',json.dumps(verified_root(-25),indent=2).encode()):
            source.write_bytes(data)
            runtime.refresh(runtime.generation,source,previous)
        e._accept_inventory.assert_not_called()
        self.assertEqual(runtime.version,previous)

    def test_missing_at_launch_and_recovery_only_rebuilds_history(self):
        self.log.unlink()
        self.bus = GameLog(self.cursor,path=self.log)
        self.assertEqual(self.bus.read_events(),[])
        events = self.feed('1.0 Net [Info]: Logged in Viewer',
                           '2.0 Game [Info]: OnStateStarted, mission type=MT_CAPTURE')
        self.assertEqual(events[-1].kind,Kind.START)
        with self.log.open('a') as f:
            f.write('3.0 Script [Info]: Got rewards\n9.0 Script [Info]: EndOfMatch.lua: Mission Succeeded\n')
        bus = GameLog(self.cursor,path=self.log)
        self.assertEqual([e.kind for e in bus.read_events()],[Kind.RESET])
        self.assertEqual(bus.history[-1]['duration'],7)

    def test_real_accept_path_and_manual_detachment(self):
        import json
        e = fixture(0)
        e.stopping = threading.Event()
        e.tail = self.bus
        e.snapshot = None
        e.stock_changes = Mock()
        e.game = GameRuntime(e,Mock())
        source = self.log.with_suffix('.stock')
        source.write_text(json.dumps(verified_root(-20)))
        e.game.select(source)
        previous = e.game.version
        # Different size guarantees a detectable file revision even on a
        # filesystem with coarse timestamps.
        source.write_text(json.dumps(verified_root(-10), indent=2))
        with patch('electron_bridge.save_last_snapshot') as cache, patch('electron_bridge.send') as send:
            e.game.refresh(e.game.generation,source,previous)
            self.assertEqual(e._inventory_source,'events')
            self.assertEqual(e.items[0].quantity,12)
            self.assertTrue(send.call_args.args[0]['automatic'])
            e.stock_changes.accept.assert_called_once_with(e.snapshot)
            cache.assert_called_once_with(e.snapshot)
            e.import_inventory({'path':str(source),'invalidate_only':True})
            self.assertEqual(e._inventory_source,'file')
            self.assertIsNone(e.game.source)

    def test_account_scope_and_owner_proof_block_stale_source(self):
        e = fixture(0)
        e.stopping = threading.Event()
        e.tail = self.bus
        e._invalidate_sales = Mock()
        e._accept_inventory = Mock()
        source = self.log.with_suffix('.stock')
        source.write_text(json.dumps(verified_root(-20)))
        e.snapshot = load_inventory_file(source, require_verified=True)
        runtime = GameRuntime(e,Mock())
        runtime.select(source)
        prev = runtime.version
        source.write_text(json.dumps(verified_root(-10),indent=2))
        e._history_epoch += 1
        runtime.refresh(runtime.generation, source, prev)
        e._accept_inventory.assert_not_called()
        runtime.select(source)
        prev = runtime.version
        source.write_text(json.dumps(verified_root(-5, owner='507f1f77bcf86cd799439022'),indent=4))
        runtime.refresh(runtime.generation, source, prev)
        e._accept_inventory.assert_not_called()
        e._invalidate_sales.assert_called_once()
        self.assertIsNone(runtime.source)

    def test_source_cannot_link_without_inventory_owner_proof(self):
        e = fixture(0)
        e.tail = self.bus
        runtime = GameRuntime(e,Mock())
        source = self.log.with_suffix('.stock')
        source.write_text(json.dumps(full_root()))
        with self.assertRaisesRegex(ValueError, 'проверенный JSON'):
            runtime.select(source)
        self.assertIsNone(runtime.source)

    def test_incomplete_a_then_b_success_replay_and_rotation(self):
        # A closed/incomplete offer must not be used to complete another trade.
        events = self.feed('1 Script [Info]: Trade.lua: DBG: HudVis 1',
                           DIALOG.replace('Buyer','Alpha'),
                           '2 Script [Info]: Trade.lua: DBG: HudVis 0',
                           '3 Script [Info]: The trade was successful!')
        self.assertIn(Kind.TRADE_UNKNOWN,[x.kind for x in events])
        self.assertNotIn(Kind.TRADE,[x.kind for x in events])
        b = ['4 Script [Info]: Trade.lua: DBG: HudVis 1',
             DIALOG.replace('Buyer','Beta'),
             '5 Script [Info]: The trade was successful!']
        events = self.feed(*b)
        trade, = [x for x in events if x.kind == Kind.TRADE]
        self.assertEqual(trade.detail.player,'Beta')
        self.assertNotIn(Kind.TRADE,[x.kind for x in self.feed(*b)])
        self.log.rename(self.log.with_suffix('.copied'))
        self.log.write_bytes(self.log.with_suffix('.copied').read_bytes())
        replay = self.bus.read_events()
        self.assertIn(Kind.RESET,[x.kind for x in replay])
        self.assertNotIn(Kind.TRADE,[x.kind for x in replay])

    def test_trade_flow_does_not_debit_or_submit_and_new_snapshot_recovers(self):
        from electron_bridge import Engine
        from trade_center import TradeJournal
        from trade_analytics import CostBasis
        from features.sessions_events.book import SessionBook
        from trade_desk import TradeDesk
        e = fixture(0)
        e.stopping = threading.Event()
        e.tail = self.bus
        e.relic_monitor = None
        e.auto = True
        e.trade = Mock(connected=True)
        e.desk = TradeDesk(e)
        e.journal = TradeJournal(self.cursor.with_suffix('.trades.json'))
        e.costs = CostBasis(self.cursor.with_suffix('.costs.json'))
        e.sessions = SessionBook(self.cursor.with_suffix('.sessions.json'), e.journal, e.costs)
        e.sessions.handle({'action':'start'})
        e._order_rows = lambda: []
        e._sale_path = self.cursor.with_suffix('.sales.json')
        e._sales_dirty = e._restored_inventory = False
        e.stock_changes = Mock()
        e.game = GameRuntime(e,Mock())
        source = self.log.with_suffix('.stock')
        source.write_text(json.dumps(verified_root(-20)))
        e.snapshot = load_inventory_file(source, require_verified=True)
        e.items = e.snapshot.items
        with patch('electron_bridge.send'), patch('electron_bridge.save_last_snapshot'):
            a = self.feed('1 Script [Info]: Trade.lua: DBG: HudVis 1',
                          DIALOG.replace('Buyer','Alpha'),
                          '2 Script [Info]: Trade.lua: DBG: HudVis 0',
                          '3 Script [Info]: The trade was successful!')
            for event in a:
                e.game.handle(event)
            self.assertTrue(e._sales_dirty)
            self.assertEqual(e.journal.entries, [])
            b = self.feed('4 Script [Info]: Trade.lua: DBG: HudVis 1',
                          DIALOG.replace('Buyer','Beta'),
                          '5 Script [Info]: The trade was successful!')
            for event in b:
                e.game.handle(event)
            event, = [event for event in b if event.kind == Kind.TRADE]
            cutoff = e._sales_changed_at
            e.game.handle(event)
            self.assertEqual(e._sales_changed_at,cutoff)
            self.assertEqual(e.items[0].quantity,12)  # No optimistic debit.
            self.assertEqual(len(e.journal.entries),1)
            self.assertEqual((e.journal.entries[0]['player'], e.journal.entries[0]['price']),('Beta',10))
            with patch('time.time',return_value=cutoff+2):
                new = verified_root(0)
                new['MiscItems'][0]['ItemCount'] = 10
                source.write_text(json.dumps(new,indent=2))
                e.import_inventory({'path':str(source),'invalidate_only':True})
            self.assertFalse(e._sales_dirty)
            self.assertEqual(e.items[0].quantity,10)
            e.game.handle(event)
            self.assertFalse(e._sales_dirty)
            self.assertEqual(len(e.journal.entries),1)
            self.assertEqual(e.trade.mock_calls,[])

    def test_cursor_ack_follows_processing_and_restart_reports_gap(self):
        previous = json.loads(self.cursor.read_text())['position']
        with self.log.open('ab') as stream:
            stream.write(b'1 Script [Info]: Got rewards\n')
        events = self.bus.read_events(commit=False)
        self.assertEqual([x.kind for x in events],[Kind.REWARDS])
        self.assertEqual(json.loads(self.cursor.read_text())['position'],previous)
        recovered = GameLog(self.cursor,path=self.log)
        self.assertEqual([x.kind for x in recovered.read_events()],[Kind.RESET])
        self.bus.ack()
        self.assertGreater(json.loads(self.cursor.read_text())['position'],previous)

    def test_relic_selection_requires_fresh_visual_guard(self):
        e = Mock(tail=self.bus)
        e.stopping.is_set.return_value = False
        send = Mock()
        runtime = GameRuntime(e,send)
        event = Event(Kind.SELECT,self.bus.session,'selection')
        runtime.tip, runtime.until = event.key, runtime.now()+20
        with patch('game_runtime.is_warframe_foreground',return_value=True), \
                patch('game_runtime.warframe_client_bounds',return_value=(0,0,100,100)), \
                patch('game_runtime.capture_warframe_client',return_value=object()), \
                patch('game_runtime.relic_selection_menu_visible',side_effect=[True,False,True,True]), \
                patch('game_advice.recommend',return_value=[{'id':'one'}]):
            runtime.preview(event)
            send.assert_not_called()
            runtime.preview(event)
            send.assert_called_once()
            self.assertEqual(send.call_args.args[0]['event'],'game_advice')
