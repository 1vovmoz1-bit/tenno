import unittest
from types import SimpleNamespace
from unittest.mock import patch
from order_market import PublicOrderMarket, parse_market_orders
from electron_bridge import Engine


def listing(side, price, user, *, rank=0, charges=None, status='online', per_trade=1):
    return {'type':side,'platinum':price,'quantity':3,'perTrade':per_trade,
            'rank':rank,'charges':charges,'user':{'ingameName':user,'slug':user.lower(),'status':status}}

class MarketPanelTests(unittest.TestCase):
    def test_buyer_list_excludes_own_user_and_keeps_online_first(self):
        payload={'data':[listing('buy',70,'CurrentUser'),listing('buy',21,'Other',status='ingame'),
             listing('buy',50,'OfflineBuyer',status='offline'),listing('sell',10,'SellerA'),
             listing('sell',20,'SellerB'),listing('buy',99,'WrongRank',rank=4)]}
        res=parse_market_orders(payload, variant={'rank':0},own_name='currentuser')
        self.assertEqual(res['average_sell'],15)
        self.assertEqual([x['name'] for x in res['buy_orders']],['Other','OfflineBuyer'])
        self.assertEqual(res['buy_orders'][0]['unit_price'],21)
        self.assertEqual(res['buy_orders'][1]['status'],'offline')
        self.assertEqual(res['sell_online_count'],2)

    def test_requires_exact_variant(self):
        payload={'data':[listing('buy',45,'Used',charges=2),listing('buy',55,'Full',charges=3)]}
        result=parse_market_orders(payload,variant={'rank':0,'charges':3})
        self.assertEqual([x['name'] for x in result['buy_orders']],['Full'])

    def test_offline_only_has_no_fake_online_average(self):
        result=parse_market_orders({'data':[listing('sell',35,'Seller',status='offline')]})
        self.assertIsNone(result['average_sell'])
        self.assertEqual(result['best_sell_visible'],35)

    def test_read_only_endpoint_and_cache(self):
        seen=[]
        def loader(url):
            seen.append(url)
            return {'data':[listing('buy',22,'Buyer')]}
        market=PublicOrderMarket(loader=loader,clock=lambda:100)
        a=market.fetch(item_id='123abc',rank=0,own_name='me')
        b=market.fetch(item_id='123abc',rank=0,own_name='me')
        self.assertEqual(a,b)
        self.assertEqual(len(seen),1)
        self.assertTrue(seen[0].endswith('/v2/orders/itemId/123abc'))
        with self.assertRaises(ValueError): market.fetch(item_id='../auth',slug='')

    def test_engine_order_market_trusts_loaded_own_order_only(self):
        from threading import RLock
        engine=Engine.__new__(Engine)
        engine.lock=RLock()
        engine.orders=[{'id':'abc','itemId':'5abcd','rank':0,'type':'sell'}]
        engine.trade=SimpleNamespace(username='me')
        engine.public_order_market=SimpleNamespace(fetch=lambda **kw:kw)
        self.assertEqual(engine.order_market({'id':'abc'})['item_id'],'5abcd')
        with self.assertRaises(ValueError):engine.order_market({'id':'other'})

if __name__=='__main__':unittest.main()
