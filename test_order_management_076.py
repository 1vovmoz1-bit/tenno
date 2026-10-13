"""Authenticated WFM order mutations; no retries or writes without explicit intent."""
import unittest
from unittest.mock import patch
from wfm_trade import WFMTradeClient, MarketAPIError, MarketUncertainError


class Transport:
    def __init__(self):
        self.orders = [dict(id='one',type='sell',quantity=5,platinum=20,visible=True),
                       dict(id='bulk',type='sell',quantity=6,platinum=8,visible=True,perTrade=3)]
        self.calls = []
        self.fail = None
    def __call__(self, method, url, headers, body=None):
        path = url.removeprefix('https://api.warframe.market/v2')
        self.calls.append((method, path, body))
        if method == 'GET' and path == '/me':
            return 200, {}, {'error':None, 'data':{'id':'me','slug':'tester'}}
        if method == 'GET' and path == '/orders/my':
            return 200, {}, {'error':None, 'data':[dict(o) for o in self.orders]}
        if self.fail == method:
            raise MarketAPIError('connection interrupted')
        if method == 'PATCH':
            target = next(o for o in self.orders if o['id'] == path.split('/')[-1])
            target.update(body)
            return 200, {}, {'error':None,'data':dict(target)}
        if method == 'DELETE':
            self.orders = [o for o in self.orders if o['id'] != path.split('/')[-1]]
            return 200, {}, {'error':None, 'data':{}}
        if method == 'POST' and path.endswith('/close'):
            target = next(o for o in self.orders if o['id'] == path.split('/')[-2])
            target['quantity'] -= body['quantity']
            if not target['quantity']:
                self.orders.remove(target)
            return 200, {}, {'error':None, 'data':{'id':'transaction'}}
        raise AssertionError((method,path))

class OrderManagementTests(unittest.TestCase):
    def setUp(self):
        self.t = Transport()
        self.c = WFMTradeClient(self.t)
        self.c.connect_with_token('TEST_TOKEN')
    def test_update_both_fields_single_patch_verified(self):
        result = self.c.update_order('one', platinum=22, quantity=4)
        self.assertEqual((result['platinum'],result['quantity']), (22,4))
        self.assertEqual([x[2] for x in self.t.calls if x[0] == 'PATCH'], [{'platinum':22,'quantity':4}])
    def test_bulk_divisibility(self):
        with self.assertRaisesRegex(ValueError,'кратно'):
            self.c.update_order('bulk',quantity=5)
        with self.assertRaisesRegex(ValueError,'кратно'):
            self.c.close_order('bulk',2)
        self.assertEqual(len([x for x in self.t.calls if x[0] in ('PATCH','POST')]), 0)
    def test_partial_sale(self):
        transaction = self.c.close_order('one',2)
        self.assertEqual(transaction['id'], 'transaction')
        self.assertEqual(self.t.orders[0]['quantity'],3)
        self.assertEqual([x[2] for x in self.t.calls if x[0] == 'POST'],[{'quantity':2}])
    def test_full_sale_removes_order(self):
        self.c.close_order('one',5)
        self.assertNotIn('one',[o['id'] for o in self.t.orders])
    def test_delete_without_sale(self):
        self.c.delete_order('one')
        self.assertNotIn('one',[o['id'] for o in self.t.orders])
        self.assertEqual([x[0] for x in self.t.calls if x[0] in ('POST','DELETE')],['DELETE'])
    def test_owner_required_before_delete(self):
        with self.assertRaises(MarketAPIError):
            self.c.delete_order('other')
        self.assertFalse(any(x[0]=='DELETE' for x in self.t.calls))
    def test_lost_post_does_not_retry(self):
        self.t.fail='POST'
        with self.assertRaises(MarketUncertainError):self.c.close_order('one',1)
        self.assertEqual(sum(x[0]=='POST' for x in self.t.calls), 1)
    def test_lost_delete_does_not_retry(self):
        self.t.fail='DELETE'
        with self.assertRaises(MarketUncertainError):self.c.delete_order('one')
        self.assertEqual(sum(x[0]=='DELETE' for x in self.t.calls),1)
    def test_reject_overclosing(self):
        with self.assertRaises(ValueError):self.c.close_order('one',6)
        self.assertEqual(sum(x[0]=='POST' for x in self.t.calls),0)

if __name__ == '__main__': unittest.main()
