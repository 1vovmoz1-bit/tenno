"""Regression checks for public WFM comparisons and read-only inventory lookup."""
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from core import Item
from electron_bridge import Engine
from order_market import parse_market_orders


def offer(side, player, price, *, status='online', qty=2, lot=1, rank=0):
    return {
        'type': side, 'rank': rank, 'platinum': price,
        'quantity': qty, 'perTrade': lot,
        'user': {'slug': player, 'ingameName':player, 'status':status},
    }


class QuickQuoteTests(unittest.TestCase):
    def test_three_competitor_sells_and_buys_are_real_online_orders(self):
        orders=[
            offer('sell','offlineseller',1,status='offline'),
            offer('sell','seller1',20), offer('sell','seller2',4,lot=2),
            offer('sell','seller3',9), offer('sell','seller4',13),
            offer('buy','offlinebuyer',900,status='offline'),
            offer('buy','buyer1',8), offer('buy','buyer2',17),
            offer('buy','buyer3',11), offer('buy','buyer4',5),
        ]
        quotes=parse_market_orders({'data':orders},variant={'rank':0})
        self.assertEqual([r['name'] for r in quotes['sell_orders']],
                         ['seller2','seller3','seller4'])
        self.assertEqual([r['unit_price'] for r in quotes['sell_orders']], [2,9,13])
        self.assertEqual(quotes['sell_orders'][0]['platinum'],4)
        self.assertEqual(quotes['sell_orders'][0]['per_trade'],2)
        self.assertEqual([r['name'] for r in quotes['buy_online_orders']],
                         ['buyer2','buyer3','buyer1'])
        self.assertTrue(all(r['status']=='online' for r in
                            quotes['sell_orders']+quotes['buy_online_orders']))

    def test_variant_and_own_user_are_not_competitors(self):
        rows=[offer('sell','own_name',1),offer('sell','ranked',2,rank=5),
              offer('sell','peer',12,rank=0),offer('buy','peerbuyer',10)]
        market=parse_market_orders({'data':rows},variant={'rank':0},own_name='own_name')
        self.assertEqual([r['name'] for r in market['sell_orders']], ['peer'])
        self.assertEqual(market['best_sell'],12)

    def test_offline_only_has_no_online_quotes(self):
        quotes=parse_market_orders({'data':[offer('sell','offline',3,status='offline')]})
        self.assertEqual(quotes['sell_orders'],[])
        self.assertIsNone(quotes['best_sell'])
        self.assertEqual(quotes['best_sell_visible'],3)

    def engine(self,item):
        engine=Engine.__new__(Engine)
        engine.lock=threading.RLock()
        engine.items=[item]
        engine.trade=SimpleNamespace(username='self')
        engine.public_order_market=SimpleNamespace(fetch=Mock(return_value={'sell_orders':[]}))
        return engine

    def test_inventory_market_restricts_to_owned_exact_item_and_rank(self):
        item=Item(key='owned',source='RawUpgrades',
                  game_ref='/Lotus/Upgrades/Mods/Test',quantity=2,
                  slug='mod_slug',market_id='verified_id',rank=2,max_rank=5)
        engine=self.engine(item)
        engine.inventory_market({'key':'owned'})
        options=engine.public_order_market.fetch.call_args.kwargs
        self.assertEqual(options['item_id'],'verified_id')
        self.assertEqual(options['rank'],2)
        self.assertEqual(options['own_name'],'self')
        with self.assertRaisesRegex(ValueError,'отсутствует'):
            engine.inventory_market({'key':'arbitrary_key'})

    def test_unverified_catalog_only_allows_read_only_quotes(self):
        item=Item(key='candidate',source='RawUpgrades',
                  game_ref='/Lotus/Upgrades/Mods/Test',quantity=2,
                  market_candidate_slug='candidate_item')
        engine=self.engine(item)
        engine.inventory_market({'key':'candidate'})
        opts=engine.public_order_market.fetch.call_args.kwargs
        self.assertEqual(opts['slug'],'candidate_item')
        self.assertEqual(opts['item_id'],'')


if __name__=='__main__':
    unittest.main()
