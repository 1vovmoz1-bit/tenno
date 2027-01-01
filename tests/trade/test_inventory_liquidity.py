"""Public BUY fixtures and isolated engine. No network calls."""
import time
from unittest import TestCase
from unittest.mock import Mock

from inventory_liquidity import _curve, estimate
from order_market import PublicOrderMarket
from tests.market import test_market_stock as stock


def bid(name, price, count, **kw):
    return dict(type='buy', visible=True, user=dict(ingameName=name, status='online'),
                platinum=price, quantity=count, **kw)


class LiquidityTests(TestCase):
    setUp = stock.MarketStockTests.setUp
    load = stock.MarketStockTests.load
    reserve = stock.MarketStockTests.reserve

    def test_exact_fresh_buy_free_stock_and_bounded_lots(self):
        self.reserve('mod', craft=2)
        orders = [stock.order('hidden', 3, rank=0, visible=False)]
        self.engine.trade = Mock(connected=True, username='Owner', session_revision=1)
        self.engine.trade.my_orders.return_value = orders
        rows = [bid('A', 9, 3, perTrade=2, rank=0), bid('B', 4, 2, rank=0),
                bid('A', 9, 3, perTrade=2, rank=0), bid('owner', 100, 8, rank=0),
                bid('C', 200, 8, rank=1), bid('D', 200, 8), bid('E', 200, 8, rank=0, charges=3),
                dict(bid('F', 200, 8, rank=0), visible=False),
                dict(bid('G', 200, 8, rank=0), type='sell'),
                dict(bid('H', 200, 8, rank=0), user={'ingameName':'H', 'status':'offline'})]
        market = self.engine.public_order_market = PublicOrderMarket(loader=lambda url: {'data': rows})
        result = self.engine.dispatch('inventory', {'liquidity_only': True})
        self.assertEqual((result['value'], result['top'][0]['quantity']), (17, 4))
        stale = estimate(self.engine._sale_stock(orders), market, 'owner', now=lambda: time.time()+91)
        self.assertEqual((stale['value'], stale['checked']), (None, 0))

    def test_cached_book_shared_but_only_verified_bids_count(self):
        load = Mock(return_value={'data':[bid('A', 12, 1), dict(bid('B', 90, 2), visible=None)]})
        market = PublicOrderMarket(loader=load)
        book = market.fetch(item_id='mod',include_book=True)
        self.assertNotIn('_verified_bid', str(book))
        self.assertEqual([r['name'] for r in market.online_bids('mod','Owner')[1]], ['A'])
        load.assert_called_once()

    def test_competing_lots(self):
        self.assertEqual(_curve(4, [dict(per_trade=3, platinum=12, quantity=3),
                                    dict(per_trade=2, platinum=7, quantity=4)])[-1], (14, 4))

    def test_set_beats_parts_only_for_one_lot(self):
        parts = [stock.Item(key, 'MiscItems', '/Lotus/'+key, 4, slug=key,
                            market_id=key, tradable=True) for key in ('barrel','receiver')]
        self.load(*parts)
        root = dict(id='item', slug='example_prime_set', tradable=True, setRoot=True,
                    setParts=[i.market_id for i in parts])
        self.engine.catalog = [dict(id=i.market_id, slug=i.slug, gameRef=i.game_ref,
                                    quantityInSet=1, tradable=True) for i in parts] + [root]
        self.engine._sale_stock([], {'set': {'slug':root['slug'], 'quantity':1}})
        def loader(url):
            return {'data':[bid('P', 20, 1), bid('Q', 5, 3)] if url.endswith('/item') else [bid('R', 6, 8)]}
        result = estimate(self.engine._sale_stock([]), PublicOrderMarket(loader=loader), 'Owner')
        self.assertEqual(result['value'], 20 + 2*2*6)
        self.assertEqual(result['matched'], 3)
