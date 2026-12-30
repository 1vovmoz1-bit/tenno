"""Cached inventory preview and rejection of publication and confirmed trade accounting."""
import tempfile
from pathlib import Path
import time
import unittest
from unittest.mock import Mock, patch

from core import Item, Snapshot
from electron_bridge import Engine
from trade_center import TradeExchange, TradeDetector
from wfm_trade import WFMTradeClient


class CachedPublicationTests(unittest.TestCase):
    def setUp(self):
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        with patch('electron_bridge.CACHE_DIR', Path(cache.name)), patch('electron_bridge.TradeJournal') as journal, \
             patch('electron_bridge.CostBasis'), \
             patch('electron_bridge.load_last_snapshot', return_value=None), \
             patch('electron_bridge.threading.Thread'):
            journal.return_value.entries = []
            self.engine = Engine()
        self.item = Item(key='stored-item', source='Recipes',
                         game_ref='/Lotus/Types/Recipes/Generic/Part', quantity=3)
        self.item.name = 'Prime Part'
        self.item.slug = 'prime_part'
        self.item.market_id = 'catalog-id'
        self.item.tradable = True
        self.item.best_sell = 12
        self.item.price_checked = time.time()
        self.engine.items = [self.item]
        self.engine.snapshot = Snapshot(None, None, time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime()), [self.item], 100,
                                        fingerprint='stored-fingerprint', verified_for_trading=False)
        self.engine.trade = Mock(connected=True, my_orders=Mock(return_value=[]),
                                 publish=Mock(return_value={'id':'order-1'}))

    def tearDown(self):
        self.engine.stopping.set()
        self.engine.pool.shutdown(wait=False, cancel_futures=True)

    def test_unverified_fragment_never_publishes_even_if_user_confirms(self):
        with self.assertRaisesRegex(ValueError, 'неполный снимок'):
            self.engine.publish({'key':self.item.key, 'quantity':1,'platinum':12,'stock_confirmed':True})
        self.engine.trade.publish.assert_not_called()

    def test_recovered_inventory_never_publishes_even_with_a_manual_price(self):
        self.engine._restored_inventory=True
        self.assertTrue(self.engine.state()['cached_inventory'])
        for flag in (True, None, False):
            self.item.tradable=flag
            self.item.price_checked=None
            with self.assertRaisesRegex(ValueError, 'Синхронизируй'):
                self.engine.publish({'key':self.item.key,'quantity':1,'platinum':17,'stock_confirmed':True})
        self.engine.trade.my_orders.assert_not_called()
        self.engine.trade.publish.assert_not_called()

    def test_fresh_manual_price_cannot_bypass_unconfirmed_tradability(self):
        self.engine.snapshot.verified_for_trading=True
        self.item.tradable=None
        self.item.price_checked=None
        with self.assertRaises(ValueError):
            self.engine.publish({'key':self.item.key,'quantity':1,'platinum':17})
        self.engine.trade.publish.assert_not_called()

    def test_known_nontradable_remains_rejected(self):
        self.engine.snapshot.verified_for_trading=True
        self.item.tradable=False
        with self.assertRaisesRegex(ValueError, 'tradable=false'):
            self.engine.publish({'key':self.item.key,'quantity':1,'platinum':12})
        self.engine.trade.publish.assert_not_called()

    def test_quantity_limit_still_enforced(self):
        self.engine.snapshot.verified_for_trading=True
        with self.assertRaisesRegex(ValueError, 'Количество'):
            self.engine.publish({'key':self.item.key,'quantity':4,'platinum':12,'stock_confirmed':True})
        self.engine.trade.publish.assert_not_called()

    def test_cached_batch_is_preview_only_even_with_stock_confirmation(self):
        self.engine._restored_inventory=True
        result=self.engine.plan({'kind':'top'})
        self.assertEqual(len(result['drafts']),1)
        with self.assertRaisesRegex(ValueError, 'Синхронизируй'):
            self.engine.publish_prepared({'confirm':True})
        self.engine.trade.publish.assert_not_called()
        self.assertFalse(result['can_publish'])
        for extra in ({}, {'plan_id':result['plan_id']}):
            with self.assertRaisesRegex(ValueError, 'Синхронизируй'):
                self.engine.publish_prepared({'confirm':True, 'stock_confirmed':True, **extra})
        self.engine.trade.publish.assert_not_called()

    def test_verified_snapshot_does_not_require_stock_checkbox(self):
        self.engine.snapshot.verified_for_trading=True
        result=self.engine.publish({'key':self.item.key,'quantity':1,'platinum':12})
        self.assertEqual(result['results'][0]['status'],'published')


class AutoCloseTests(unittest.TestCase):
    def setUp(self):
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        with patch('electron_bridge.CACHE_DIR', Path(cache.name)), patch('electron_bridge.TradeJournal') as journal, \
             patch('electron_bridge.CostBasis'), \
             patch('electron_bridge.load_last_snapshot',return_value=None), \
             patch('electron_bridge.threading.Thread'):
            journal.return_value.entries = []
            self.engine=Engine()
        self.engine.trade._token='demo-session'
        self.engine.auto=True
        self.engine.orders=[{'id':'my-order','itemId':'item-id','type':'sell',
                             'quantity':4,'platinum':10,'visible':True}]
        self.engine.catalog=[{'id':'item-id', 'i18n':{'en':{'name':'Prime Part'}}}]
        self.engine.inquiries=[{'sender':'Buyer','order_id':'my-order','stamp':time.time()}]
        # Inline executor: no race or internet mutation in regression tests.
        self.engine.pool.submit=lambda function: function()
        self.engine.close_order=Mock(return_value={'orders':[{'id':'my-order','quantity':3}], 'state':{'orders_count':1}})

    def tearDown(self):
        self.engine.stopping.set()

    def trade(self,qty=1,seen_at=None):
        return TradeExchange(token='trade-unique',player='Buyer',
                             offered=(('Prime Part',qty),),received=(),
                             offered_platinum=0,received_platinum=10*qty,
                             seen_at=seen_at or time.time())

    def test_successful_single_item_suggests_one_for_confirmation(self):
        with patch('electron_bridge.send') as send:
            self.engine._record_game(self.trade())
        self.engine.close_order.assert_not_called()
        send.assert_any_call({'event':'order_close_suggested',
                              'value':{'id':'my-order','quantity':1,'name':'Prime Part'}})

    def test_successful_last_item_suggests_full_close_for_confirmation(self):
        self.engine.orders[0]['quantity']=1
        with patch('electron_bridge.send') as send:
            self.engine._record_game(self.trade())
        self.engine.close_order.assert_not_called()
        send.assert_any_call({'event':'order_close_suggested',
                              'value':{'id':'my-order','quantity':1,'name':'Prime Part'}})
        # WFMTradeClient.close_order verifies that qty=1 creates a close transaction
        # and leaves no active order (tests/market/test_order_management_076.py).

    def test_no_automatic_mutation_when_disabled(self):
        self.engine.auto=False
        with patch('electron_bridge.send'):
            self.engine._record_game(self.trade())
        self.engine.close_order.assert_not_called()

    def test_no_mutation_when_wrong_price_or_buyer(self):
        self.engine.inquiries[0]['sender']='SomeoneElse'
        with patch('electron_bridge.send'):
            self.engine._record_game(self.trade())
        self.engine.close_order.assert_not_called()

    def test_duplicate_trade_event_does_not_reclose(self):
        trade=self.trade()
        with patch('electron_bridge.send') as send:
            self.engine._record_game(trade)
            self.engine._record_game(trade)
        self.engine.close_order.assert_not_called()
        self.assertEqual(sum(call.args[0]['event']=='order_close_suggested' for call in send.call_args_list), 1)

    def test_cancelled_dialog_not_recorded_as_success(self):
        detector=TradeDetector()
        dialog='Dialog::CreateOkCancel - You are offering: Prime Part x 1 and will receive from Buyer the following: Platinum x 10, title=trade'
        self.assertIsNone(detector.feed(dialog))
        self.assertIsNone(detector.feed('The trade was cancelled'))


if __name__=='__main__': unittest.main()
