import time
import unittest
from unittest.mock import patch
from core import Item
from planner import make_draft
from wfm_trade import (WFMTradeClient, MarketAPIError, MarketAuthError, MarketUncertainError,
                       order_body, requiem_candidates, publish_batch, has_matching_order)

class FakeTransport:
    def __init__(self):
        self.calls=[]
        self.orders=[]
        self.fail_post=None
    def __call__(self, method, url, headers, body=None):
        self.calls.append((method,url,headers,body))
        if url.endswith('/auth/signin'):
            if body['email']!='demo@test.example':return 400,{},{}
            return 200,{'Authorization':'JWT DEMO_KEY'}, {'payload':{'user':{'ingame_name':'Tester'}}}
        if url.endswith('/me'):
            if headers.get('Cookie')!='JWT=DEMO_KEY':return 401,{},{}
            return 200,{}, {'data':{'id':'demo_user'},'error':None}
        if url.endswith('/orders/my'):
            if headers.get('Cookie') != 'JWT=DEMO_KEY':return 401,{},{}
            return 200,{}, {'data':list(self.orders),'error':None}
        if url.endswith('/order') and method=='POST':
            if self.fail_post:raise self.fail_post
            record=dict(body);record['id']='WFM-ORDER-'+str(len(self.orders)+1)
            self.orders.append(record)
            return 201,{}, {'data':record,'error':None}
        raise AssertionError((method,url))

def requiem(name='Риз', price=8, quantity=4, charged=True, source='RawUpgrades'):
    it=Item(key=f'{name}-{source}',source=source,game_ref='/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod',
            quantity=quantity,rank=0,charges=3 if charged else None)
    it.slug='ris';it.market_id='ITEM-ID';it.tradable=True
    it.best_sell=price;it.price_checked=time.time();it.bulk=False
    it.max_charges=3  # Simulated fresh WFM item-detail preflight before a write
    return it

class TradingTests(unittest.TestCase):
    def test_login_does_not_expose_unverified_session_to_status_readers(self):
        observed = []
        fake = FakeTransport()

        def transport(method, url, headers, body):
            observed.append((client.connected, client.token, client.username))
            return fake(method, url, headers, body)

        client = WFMTradeClient(transport)
        client.connect_with_token('DEMO_KEY')
        self.assertEqual(observed, [(False, None, '')] * 2)
        with self.assertRaises(MarketAPIError):
            client.connect_with_token('BAD_KEY')
        self.assertEqual(observed[-1], (True, 'DEMO_KEY', ''))
        self.assertEqual(client.token, 'DEMO_KEY')
        self.assertEqual(client.session_revision, 1)

    def test_confirmed_session_then_real_publish(self):
        fake=FakeTransport();client=WFMTradeClient(fake)
        client.connect_with_token('DEMO_KEY')
        it=requiem()
        draft=make_draft(it,'x',quantity=4)
        orders=publish_batch(client,[draft],{it.key:it},'x')
        self.assertEqual(orders[0][1],'published')
        self.assertEqual(len(fake.orders),1)
        self.assertEqual(fake.orders[0]['quantity'],4)
        self.assertTrue(fake.orders[0]['visible'])
        self.assertEqual(fake.orders[0]['charges'],3)
        self.assertEqual(fake.orders[0]['type'],'sell')
        self.assertEqual(fake.orders[0]['platinum'],8)

    def test_duplicate_is_not_posted(self):
        fake=FakeTransport();fake.orders=[{'type':'sell','itemId':'ITEM-ID','id':'ALREADY', 'charges':3}]
        c=WFMTradeClient(fake);c.connect_with_token('DEMO_KEY')
        it=requiem();d=make_draft(it,'x')
        res=publish_batch(c,[d],{it.key:it},'x')
        self.assertEqual(res[0][1],'duplicate')
        self.assertFalse(any(method=='POST' and url.endswith('/order') for method,url,*_ in fake.calls))

    def test_unknown_charges_are_blocked(self):
        it=requiem(charged=False)
        ds,skipped=requiem_candidates([it],'snap')
        self.assertEqual(ds,[])
        self.assertTrue(skipped)

    def test_price_threshold_is_strict_and_quantities_are_all(self):
        it=requiem(price=5)
        ds,_=requiem_candidates([it],'x')
        self.assertEqual(ds,[])
        it.best_sell=6
        ds,_=requiem_candidates([it],'x')
        self.assertEqual(len(ds),1)
        self.assertEqual(ds[0].quantity,4)

    def test_equipped_requiem_not_offered(self):
        it=requiem(quantity=0)
        ds,_=requiem_candidates([it],'x')
        self.assertEqual(ds,[])

    def test_stale_price_does_not_publish(self):
        it=requiem();d=make_draft(it,'x')
        it.price_checked-=1800;d.based_on_time-=1800
        fake=FakeTransport();c=WFMTradeClient(fake);c.connect_with_token('DEMO_KEY')
        with self.assertRaises(MarketAPIError):publish_batch(c,[d],{it.key:it},'x')
        self.assertEqual(fake.orders,[])

    def test_write_error_stops_after_first_item(self):
        fake=FakeTransport();fake.fail_post=MarketAPIError('HTTP 400')
        c=WFMTradeClient(fake);c.connect_with_token('DEMO_KEY')
        it=requiem()
        d=make_draft(it,'x')
        res=publish_batch(c,[d],{it.key:it},'x')
        self.assertEqual(res[0][1],'failed')
        self.assertEqual(len(fake.orders),0)

    def test_uncertain_post_stops_without_retry(self):
        fake=FakeTransport();fake.fail_post=MarketUncertainError('request unknown')
        c=WFMTradeClient(fake);c.connect_with_token('DEMO_KEY')
        it=requiem()
        d=make_draft(it,'x')
        res=publish_batch(c,[d],{it.key:it},'x')
        self.assertEqual(res[0][1],'uncertain')
        self.assertEqual(sum(1 for method,url,*_ in fake.calls if method=='POST' and url.endswith('/order')),1)

    def test_api_key_never_appears_in_created_order(self):
        fake=FakeTransport();c=WFMTradeClient(fake);c.connect_with_token('DEMO_KEY')
        it=requiem();d=make_draft(it,'x')
        publish_batch(c,[d],{it.key:it},'x')
        body=fake.calls[-1][3]
        self.assertNotIn('token',body)
        self.assertNotIn('password',body)

    def test_rejects_unconfirmed_trade_status(self):
        fake=FakeTransport();c=WFMTradeClient(fake);c.connect_with_token('DEMO_KEY')
        it=requiem();d=make_draft(it,'x');it.tradable=None
        with self.assertRaises(MarketAPIError):publish_batch(c,[d],{it.key:it},'x')

    def test_non_requiem_rank_serialization(self):
        it=Item('test','Upgrades','/Lotus/Mods/Test',1,rank=5)
        it.max_rank=10
        it.slug='test_mod';it.market_id='ID';it.tradable=True;it.best_sell=25;it.price_checked=time.time()
        d=make_draft(it,'x')
        self.assertEqual(order_body(d,it)['rank'],5)
        self.assertNotIn('charges',order_body(d,it))

if __name__=='__main__':unittest.main()
