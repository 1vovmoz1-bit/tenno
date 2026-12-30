"""Regression tests for the Requiem market-pane fix in TENNO TRADE 0.2.8."""
import unittest
from unittest.mock import patch
from core import Item, fetch_item_orders, filter_live_orders

REF='/Lotus/Upgrades/Mods/Immortal/ImmortalThreeMod'


def item(charges=3):
    it = Item('x', 'RawUpgrades', REF, 3 if charges==3 else 0, charges=charges)
    it.slug='oul_requiem_mod'
    it.max_charges=3
    return it


class MarketOrderFixTests(unittest.TestCase):
    def test_top_server_verified_orders_fill_missing_charges_and_status(self):
        """Old pane showed 0 even if /top had real online orders."""
        src=[{'id':'a','type':'sell','platinum':29,'quantity':3,'visible':True,
              'user':{'ingameName':'TennoA'}}]
        with patch('core.request_json', side_effect=[
            {'data':src},
            {'data':{'sell':[{'id':'a','platinum':29,'quantity':3,
                               'user':{'ingameName':'TennoA'}}],
                     'buy':[{'id':'b','platinum':18,'quantity':1,
                             'user':{'ingameName':'TennoB'}}]}}
        ]) as request:
            data=fetch_item_orders(item())
        self.assertEqual(request.call_count,2)
        self.assertEqual(len(data),2)  # duplicate listing merged by order id
        self.assertEqual([x['platinum'] for x in filter_live_orders(data,item(),'sell')],[29])
        self.assertEqual([x['platinum'] for x in filter_live_orders(data,item(),'buy')],[18])
        self.assertEqual(next(o for o in data if o['id']=='a')['charges'],3)

    def test_offline_and_wrong_charge_not_leaked_by_full_endpoint(self):
        full=[
            {'id':'offline','type':'buy','platinum':25,'charges':3,
             'user':{'status':'offline'}},
            {'id':'used','type':'buy','platinum':17,'charges':1,
             'user':{'status':'online'}},
            {'id':'correct','type':'buy','platinum':19,'charges':3,
             'user':{'status':'online'}}]
        with patch('core.request_json',side_effect=[
            {'data':full},{'data':{'sell':[],'buy':[]}}
        ]):
            data=fetch_item_orders(item())
        self.assertEqual([o['id'] for o in filter_live_orders(data,item(),'buy')],['correct'])

    def test_unknown_charge_market_browsing_is_allowed_but_not_trade_validation(self):
        used=item(None)
        with patch('core.request_json',side_effect=[
            {'data':[]},
            {'data':{'sell':[{'id':'s','platinum':12,'charges':1,
                              'user':{'status':'online'}}], 'buy':[]}}
        ]) as rq:
            data=fetch_item_orders(used)
        self.assertEqual([o['charges'] for o in filter_live_orders(data,used,'sell')],[1])
        self.assertEqual(rq.call_args_list[1].args[0],
            'https://api.warframe.market/v2/orders/item/oul_requiem_mod/top')

    def test_top_failure_keeps_full_list(self):
        full=[{'type':'buy','platinum':11,'charges':3,'user':{'status':'online'}}]
        with patch('core.request_json',side_effect=[{'data':full},RuntimeError('top offline')]):
            data=fetch_item_orders(item())
        self.assertEqual(filter_live_orders(data,item(),'buy'),full)

    def test_full_failure_keeps_top_list(self):
        with patch('core.request_json',side_effect=[RuntimeError('full offline'),
            {'data':{'sell':[], 'buy':[{'platinum':9,'user':{'status':'online'}}]}}]):
            data=fetch_item_orders(item())
        self.assertEqual(filter_live_orders(data,item(),'buy')[0]['platinum'],9)

    def test_both_fail_report_error_not_fake_zero(self):
        with patch('core.request_json',side_effect=[RuntimeError('full'),RuntimeError('top')]):
            with self.assertRaisesRegex(RuntimeError,'общий список: full; топ-ордера: top'):
                fetch_item_orders(item())

    def test_do_not_approve_mismatched_server_charge(self):
        with patch('core.request_json',side_effect=[{'data':[]},
            {'data':{'sell':[{'platinum':22,'charges':1,'user':{'status':'online'}}],'buy':[]}}]):
            data=fetch_item_orders(item())
        self.assertEqual(filter_live_orders(data,item(),'sell'),[])

if __name__ == '__main__': unittest.main()
