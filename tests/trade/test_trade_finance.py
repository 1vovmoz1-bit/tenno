"""Offline journal accounting. Each price is the total platinum for an exchange."""
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.trade.test_analytics_083 import trade
from trade_analytics import CostBasis, cost_key, personal_report


NOW = datetime(2026, 10, 12, 12)
ITEM = 'Зазубрины (R5)'


def deal(hour, direction, amount, qty=1, name=ITEM, day=12):
    return trade(f'2026-10-{day:02d} {hour:02d}:00:00', direction, amount, name, qty, f'{day}-{hour}')


def report(*rows, costs=None):
    return personal_report(rows, costs, period='1d', today=NOW)


class ActualFinance(unittest.TestCase):
    def test_fifo_weighted_prices_and_unrealized_stock(self):
        rows = [deal(1, 'buy', 12, 2), deal(2, 'buy', 30, 3),
                deal(3, 'sell', 30, 3), deal(4, 'sell', 7)]
        data = report(*reversed(rows))
        self.assertEqual((data['revenue'], data['expenses'], data['cash_flow']), (37, 42, -5))
        self.assertEqual((data['cost_of_sales'], data['realized_profit']), (32, 5))
        self.assertEqual(data['known_profit'], data['realized_profit'])
        self.assertEqual((data['average_sell_price'], data['average_buy_price']), (9.25, 8.4))
        self.assertEqual(data['purchases'][0]['average_price'], 8.4)
        self.assertEqual(data['sales'][0], {
            'name': ITEM, 'qty': 4, 'count': 2, 'total': 37, 'average_price': 9.25,
            'known_sales': 2, 'unknown_sales': 0, 'cost_of_sales': 32, 'realized_profit': 5,
        })

    def test_cutoff_preserves_lots_and_consumes_earlier_sales(self):
        buy = deal(1, 'buy', 18, 2, day=9)
        data = report(buy, buy, deal(3, 'sell', 20, day=10),
                      deal(1, 'sell', 7), deal(2, 'sell', 100))
        self.assertEqual((data['expenses'], data['revenue'], data['trades']), (0, 107, 2))
        self.assertIsNone(data['average_buy_price'])
        self.assertEqual((data['cost_of_sales'], data['realized_profit']), (9, -2))
        self.assertEqual((data['known_sales'], data['unknown_sales']), (1, 1))
        self.assertEqual(data['sales'][0]['unknown_sales'], 1)

    def test_no_lookahead_or_partial_fabrication(self):
        data = report(deal(1, 'sell', 50), deal(2, 'buy', 12),
                      deal(3, 'sell', 20, 2), deal(4, 'sell', 11))
        self.assertEqual(data['unknown_sales'], 3)
        for key in ('known_profit', 'realized_profit', 'cost_of_sales'):
            self.assertIsNone(data[key])
        self.assertIsNone(data['sales'][0]['realized_profit'])

    def test_no_cross_rank_matching_and_explicit_cost_takes_precedence(self):
        data = report(deal(1, 'buy', 20, 2), deal(2, 'sell', 30, name='Зазубрины (R4)'),
                      deal(3, 'sell', 15), costs={'Зазубрины (Rank 5)': 3.5})
        self.assertEqual(data['unknown_sales'], 1)
        self.assertEqual((data['cost_of_sales'], data['realized_profit']), (3.5, 11.5))
        self.assertEqual(cost_key('Зазубрины ' + '\ue114' * 5 + '\ue112'), cost_key(ITEM))

    def test_bundles_and_barter_consume_stock_without_creating_unit_prices(self):
        bundle = deal(2, 'sell', 60, None)
        bundle['offered'] = [[ITEM, 1], ['Второй', 2]]
        barter = deal(3, 'exchange', 0)
        barter.update(offered=[[ITEM, 1]], received=[['Третий', 1]])
        data = report(deal(1, 'buy', 20, 2), bundle, barter, deal(4, 'sell', 15))
        self.assertEqual((data['other'], data['revenue'], data['average_sell_price']), (1, 75, 15))
        self.assertIsNone(data['sales'][0]['average_price'])
        self.assertEqual(data['unknown_sales'], 2)
        self.assertIsNone(data['realized_profit'])

    def test_unknown_purchase_price_and_unconfirmed_orders_do_not_become_cost(self):
        bundle = deal(1, 'buy', 30, None)
        bundle['received'] = [[ITEM, 1], ['Второй', 1]]
        fake = deal(2, 'buy', 99)
        data = report(bundle, dict(fake, event='wfm_changed'), dict(fake, event='inquiry'),
                      deal(3, 'buy', 12), deal(4, 'sell', 10), deal(5, 'sell', 13))
        self.assertEqual((data['expenses'], data['average_buy_price']), (42, 12))
        self.assertEqual((data['inquiries_count'], data['changed_orders_count']), (1, 1))
        self.assertEqual((data['known_sales'], data['unknown_sales'], data['realized_profit']), (1, 1, 1))

    def test_invalid_prices_quantities_and_boolean_cost_are_never_free(self):
        data = report(deal(1, 'buy', False), deal(2, 'sell', 12), deal(3, 'sell', 15, False),
                      costs={ITEM: False})
        self.assertEqual((data['incomplete_trades'], data['unknown_sales']), (1, 2))
        self.assertEqual((data['average_sell_price'], data['revenue']), (12, 27))
        self.assertIsNone(data['cost_of_sales'])

    def test_cost_store_preserves_ranks_and_does_not_commit_a_failed_write(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'costs.json'
            path.write_text(json.dumps({'Неверный': False, 'Старый': 3}), encoding='utf-8')
            costs = CostBasis(path)
            costs.set(ITEM, '4,5')
            costs.set('Зазубрины (R4)', '0')
            with patch('trade_analytics.os.replace', side_effect=OSError('offline')):
                with self.assertRaises(OSError):
                    costs.set(ITEM, 1)
            self.assertEqual(costs.values, {cost_key(ITEM): 4.5, 'зазубрины (r4)': 0, 'старый': 3})
            self.assertEqual(CostBasis(path).values, costs.values)
            self.assertFalse(path.with_suffix('.tmp').exists())
