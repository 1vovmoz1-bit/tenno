"""Focused migration tests: private IPC engine, safety gates, no WFM mutation replay."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from core import Item, Snapshot
from electron_bridge import Engine, number, string
from market_media import market_media

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        with patch('electron_bridge.TradeJournal') as journal, patch('electron_bridge.CostBasis'), patch('electron_bridge.load_last_snapshot',return_value=None), patch('electron_bridge.threading.Thread'):
            journal.return_value.entries=[]
            journal.return_value.report_page.return_value=([], [], 0, 0)
            self.e=Engine()
        self.item=Item(key='key',source='RawUpgrades',game_ref='/Lotus/Upgrades/Mods/Test',quantity=3,
                       rank=0,max_rank=5,tradable=True,market_id='market',slug='test_mod',name='Test Mod',
                       best_sell=15,best_buy=12,price_checked=0)
        self.e.items=[self.item]
    def tearDown(self):
        self.e.stopping.set()
        self.e.pool.shutdown(wait=False,cancel_futures=True)
        self.tmp.cleanup()

    def test_commands_reject_unknown(self):
        with self.assertRaises(ValueError): self.e.dispatch('run arbitrary command', {})

    def test_login_not_exposed_in_renderer_state(self):
        self.e.trade._token='secret'
        self.assertNotIn('secret', str(self.e.state()))

    def test_stock_is_read_only_when_snapshot_unverified(self):
        self.e.snapshot=Snapshot(None,None,'now',[self.item],1,fingerprint='a',verified_for_trading=False)
        with self.assertRaisesRegex(ValueError,'неполный снимок'):
            self.e.publish({'key':'key','quantity':1,'platinum':15})

    def test_price_updates_reuse_existing_logic(self):
        with patch('electron_bridge.fetch_top_orders') as price:
            result=self.e.price({'key':'key'})
        price.assert_called_once_with(self.item)
        self.assertEqual(result['name'],'Test Mod')

    def test_edit_missing_wfm_connection_fails(self):
        with self.assertRaises(Exception): self.e.update_order({'id':'order','platinum':30})

    def test_rejected_quantities_never_call_trade_client(self):
        with patch.object(self.e.trade,'update_order') as update:
            with self.assertRaises(ValueError): self.e.update_order({'id':'order','quantity':0})
        update.assert_not_called()

    def test_deletion_requires_owned_order(self):
        with self.assertRaises(Exception): self.e.delete_order({'id':'test'})

    def test_auto_defaults_off(self):
        self.assertFalse(self.e.state()['auto'])
        self.assertTrue(self.e.set_auto({'enabled':True})['auto'])

    def test_relic_scan_requires_real_catalog(self):
        with self.assertRaisesRegex(ValueError,'каталог'):
            self.e.relic_scan({})

    def test_stats_use_real_journal_only(self):
        report=self.e.stats({'period':'7d'})['personal']
        self.assertEqual(report['trades'],0)
        self.assertIsNone(report['known_profit'])

    def test_invalid_status_rejected(self):
        with self.assertRaises(ValueError): self.e.wfm_status({'status':'leak'})

    def test_helpers_bound_input(self):
        with self.assertRaises(ValueError): number(0,1,5,'n')
        with self.assertRaises(ValueError): string('',30)

if __name__=='__main__': unittest.main()
