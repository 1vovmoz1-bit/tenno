"""Offline goal IPC regression and repeatable payload measurement."""
import json
from pathlib import Path
import subprocess
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.trade import test_sales_planner_bridge as fixtures
from features.goal_engine import sources
from features.sessions_events.book import SessionBook
from sales_planner import DEFAULT_RULE, ReserveBook
from trade_analytics import CostBasis
from trade_center import TradeJournal


def size(value):
    return len(json.dumps(value, ensure_ascii=True, default=str, separators=(',', ':')).encode())


class GoalVersions(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.SalesPlannerBridgeTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.root = fixture.directory
        engine = self.engine = fixture.engine
        engine.relic_prices = None
        engine.trade.session_revision = 1
        engine.orders = [fixtures.order(fixture.item, 'buy', 2)]
        engine._goal_orders = (engine.orders, 1, time.time())
        engine.journal = TradeJournal(self.root / 'journal.json')
        engine.sessions = SessionBook(self.root / 'session.json', engine.journal, CostBasis(self.root / 'costs.json'))
        engine.goal_money({'action': 'start'})
        self.item = fixture.item
        rows = [dict(id='/Lotus/Frame'+str(i), name_ru=f'Варфрейм {i}', name_en=f'Frame {i}',
                     kind='item', category='Warframes', quantity=0) for i in range(3999)]
        rows.append(dict(id=self.item.game_ref, kind='item', category='Mods', quantity=8, name_en='Example'))
        self.collection = self.enterContext(patch.object(sources, 'collection_snapshot',
            return_value=dict(items=rows, synced=engine.snapshot.synced_utc)))
        self.enterContext(patch.object(sources, '_cached_category', return_value=[]))
        self.routes = self.enterContext(patch.object(sources, 'project_routes', wraps=sources.project_routes))
        self.stock = self.enterContext(patch.object(sources, '_stock', wraps=sources._stock))

    def test_repeat_and_changes(self):
        engine = self.engine
        def fetch(**args):
            return engine.dispatch('goal_snapshot', args)

        first = fetch()
        for _ in range(3):
            repeat = fetch(known=first['versions'])
            self.assertTrue({'items', 'sales', 'build'}.isdisjoint(repeat))
        self.assertEqual((self.collection.call_count, self.routes.call_count, self.stock.call_count), (1, 1, 1))
        print('Goal IPC bytes (full, repeat)', size(first), size(repeat))
        engine.journal.add('game_trade', event_id='new', direction='sell', price=71)
        money = fetch(known=first['versions'])
        self.assertEqual(money['finance']['revenue'], 71)
        self.assertEqual(money['versions'], first['versions'])
        self.assertEqual(self.stock.call_count, 1)
        engine.orders[0]['quantity'] = 3
        orders = fetch(known=money['versions'])
        self.assertEqual(orders['buyCommitment'], 30)
        self.assertEqual(self.stock.call_count, 2)
        book = ReserveBook(self.root / 'sale_reserves_v1.json')
        book.raise_craft({self.item.key: (DEFAULT_RULE, 8)})
        held = fetch(known=orders['versions'])
        self.assertEqual(held['sales'], [])
        self.assertEqual((self.collection.call_count, self.routes.call_count, self.stock.call_count), (1, 1, 3))
        engine.price_cache.save(self.item)
        fetch(known=held['versions'])
        # A ranked mod cannot replace an unranked farm quote.
        self.assertEqual(self.routes.call_count, 1)
        self.assertEqual(self.stock.call_count, 4)
        engine._goal_orders = (engine.orders, 1, time.time()-302)
        expired = fetch(known=held['versions'])
        self.assertIsNone(expired['buyCommitment'])
        with self.assertRaises(ValueError):
            fetch(known={'invalid': 'x'})
        subprocess.run(['node', str(Path(__file__).with_name('versions.mjs'))],
                       input=json.dumps([first, repeat, money, orders, held]), text=True, check=True)

    def test_running_session_and_price_expiry(self):
        engine = self.engine
        engine.catalog = [dict(id='frame', slug='frame', i18n={'en': {'name':'Frame 0'}})]
        key = 'verified:frame|r:-|c:-'
        quote = engine.price_cache.entries[key] = dict(timestamp=time.time(), sell=21)
        clock = [100]
        engine.sessions.clock = lambda: clock[0]
        engine.sessions.handle({'action':'start'})
        engine.sessions.record_trade(SimpleNamespace(event_id='test'), direction='sell', price=10)
        clock[0] += 60
        first = engine.goal_snapshot({})
        self.assertEqual(first['hourly'], 600)
        self.assertEqual(first['items'][0]['price'], 21)
        clock[0] += 60
        second = engine.goal_snapshot({'known':first['versions']})
        self.assertEqual(second['hourly'], 300)
        self.assertNotIn('items', second)
        quote['sell'] = 22
        changed = engine.goal_snapshot({'known':second['versions']})
        self.assertEqual(changed['items'][0]['price'], 22)
        quote['timestamp'] -= 1801
        stale = engine.goal_snapshot({'known':changed['versions']})
        self.assertTrue(stale['items'][0]['stale'])
        self.assertIsNone(stale['items'][0]['price'])
        self.assertEqual(self.collection.call_count, 1)

    def test_selected_recipe_changes_only_the_required_projection(self):
        rows = self.collection.return_value['items']
        target, ore = '/Lotus/Frame5', '/Lotus/Ore'
        rows[5]['recipe'] = dict(output=1, ingredients=[dict(id=ore, quantity=3)])
        rows.append(dict(id=ore, name='Руда', category='Resources', kind='component', quantity=0))
        self.engine.snapshot.balances = {'credits': 0}
        first = self.engine.goal_snapshot({})
        self.assertTrue(first['items'][-1]['choiceOnly'])
        self.assertEqual(first['balances'], {'credits': 0})
        second = self.engine.goal_snapshot({'targetId':target, 'known':first['versions']})
        self.assertEqual(second['items'][5]['recipe'], rows[5]['recipe'])
        self.assertEqual(second['items'][-1]['free'], 0)
        self.assertNotIn('sales', second)
        self.assertEqual(self.routes.call_count, 1)
        self.assertEqual(self.collection.call_count, 1)
        with self.assertRaises(ValueError):
            self.engine.goal_snapshot({'targetId':'not an asset'})
