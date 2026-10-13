"""Narrow regression tests for market analytics and local cash accounting."""
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from trade_analytics import closed_order_week, personal_report, CostBasis


def stats(rows):
    return {'payload': {'statistics_closed': {'90days': rows}}}


def row(day, price, volume):
    return {'datetime': f'{day}T00:00:00+00:00', 'median': price, 'volume': volume}


def trade(when, direction, amount, name, qty, token):
    out = {'event': 'game_trade', 'when': when, 'direction': direction,
           'price': amount, 'name': name, 'quantity': qty, 'trade_token': token}
    if direction == 'sell':
        out['offered'] = [[name, qty]]
    else:
        out['received'] = [[name, qty]]
    return out


class MarketWeek(unittest.TestCase):
    def test_last_seven_days_not_90(self):
        data=stats([row('2026-10-04', 100, 80), row('2026-10-06', 10, 5),
                    row('2026-10-11', 20, 10), row('2026-10-13', 1000, 1)])
        result=closed_order_week(data, today=date(2026, 10, 12))
        self.assertEqual(result['volume'],15)
        self.assertEqual(result['turnover'],250)
        self.assertEqual(result['days'],2)
        self.assertEqual(result['median'],20)

    def test_no_stats_no_fabricated_sales(self):
        self.assertIsNone(closed_order_week({'payload': {}}, today=date(2026, 10, 12)))
        self.assertIsNone(closed_order_week(stats([row('2026-10-11',0,8)]),today=date(2026, 10, 12)))

    def test_duplicate_day_cannot_double_count(self):
        result=closed_order_week(stats([row('2026-10-11',10,20),row('2026-10-11',12,30)]),
                                 today=date(2026,10,12))
        self.assertEqual(result['volume'],30)


class PrivateAccounting(unittest.TestCase):
    now=datetime(2026,10,12,12,0,0)

    def test_count_game_exchanges_not_order_closures(self):
        entries=[trade('2026-10-11 13:00:00','sell',40,'Serration',2,'one'),
                 trade('2026-10-11 14:00:00','buy',13,'Other',1,'two'),
                 {'event':'wfm_changed','when':'2026-10-11 15:00:00',
                  'operation':'close','quantity':2,'price':40}]
        result=personal_report(entries,{'serration': 5},today=self.now)
        self.assertEqual(result['revenue'],40)
        self.assertEqual(result['expenses'],13)
        self.assertEqual(result['cash_flow'],27)
        self.assertEqual(result['known_profit'],30)
        self.assertEqual(result['trades'],2)

    def test_unknown_cost_never_counts_as_free(self):
        result=personal_report([trade('2026-10-11 13:00:00','sell',40,'Serration',2,'a')],
                               today=self.now)
        self.assertIsNone(result['known_profit'])
        self.assertEqual(result['unknown_sales'],1)

    def test_explicit_zero_cost_is_valid(self):
        result=personal_report([trade('2026-10-11 13:00:00','sell',40,'Serration',2,'a')],
                               {'serration':0},today=self.now)
        self.assertEqual(result['known_profit'],40)

    def test_duplicate_and_date_limits(self):
        rows=[trade('2026-10-11 13:00:00','sell',40,'Serration',2,'a')]*2
        rows +=[trade('2026-09-01 13:00:00','sell',100,'Serration',1,'old')]
        result=personal_report(rows,{'serration':1},period='7d',today=self.now)
        self.assertEqual(result['revenue'],40)
        self.assertEqual(result['trades'],1)

    def test_multiple_items_no_imaginary_profit(self):
        row=trade('2026-10-11 13:00:00','sell',90,'Set',None,'multi')
        row['offered']=[['A',1],['B',1]]
        result=personal_report([row],{'a':2,'b':3},today=self.now)
        self.assertIsNone(result['known_profit'])
        self.assertEqual(result['revenue'],90)

    def test_atomic_cost_store(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'cost.json'
            costs=CostBasis(path)
            costs.set('Serration', '3,5')
            self.assertEqual(CostBasis(path).values['serration'],3.5)
            with self.assertRaises(ValueError):costs.set('Serration','-1')
            self.assertEqual(CostBasis(path).values['serration'],3.5)


if __name__=='__main__':unittest.main()
