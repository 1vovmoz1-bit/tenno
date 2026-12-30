"""Use the real sale and farm projections. All account, price and drop data are fixtures."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time
import unittest
from unittest.mock import patch

from features.goal_engine.sources import snapshot
from market_stock import MAX_INVENTORY_AGE
from tests.trade import test_sales_planner_bridge as fixtures


class PrimeAndDeadlines(unittest.TestCase):
    def test_planner_choices_are_indivisible_and_fissures_expire(self):
        fix = fixtures.SalesPlannerBridgeTests()
        fix.setUp()
        self.addCleanup(fix.doCleanups)
        views = []
        end = int(time.time()) + 60
        engine = fix.engine
        engine.trade.session_revision = 1
        for price, choice, total in [(48, 'set', 48), (30, 'parts', 33)]:
            fix.add_bundle(price)
            engine.catalog[-1].update(name_ru='Тестовый комплект', name_en='Prime Set')
            engine._goal_orders = (engine.orders, engine.trade.session_revision, time.time())
            def equipment(ref, name_ru, name_en, part):
                return dict(id=ref, name_ru=name_ru, name_en=name_en, category='Warframes', kind='item',
                            quantity=0, mastery={'status':'unmastered'},
                            recipe={'output':1,'ingredients':[{'id':part,'quantity':1}]})
            catalog = dict(synced=engine.snapshot.synced_utc, items=[
                equipment('/Lotus/Wisp', 'Висп Прайм', 'Wisp Prime', fix.barrel.game_ref),
                equipment('/Lotus/Volt', 'Вольт', 'Volt', fix.blueprint.game_ref),
                dict(id=fix.barrel.game_ref, kind='component', category='Components',
                     quantity=2, name_ru='Ствол', name_en='Barrel'),
                dict(id=fix.blueprint.game_ref, kind='blueprint', category='Recipes',
                     quantity=1, name_ru='Чертёж', name_en='Blueprint')])
            relics = dict(tables=[dict(id='Lith C3', state='Intact', rewards=[
                dict(id=fix.barrel.game_ref, name='Barrel', chance=25)])],
                inventory=[dict(id='Lith C3',state='Intact',quantity=1)])
            engine._farm_world = dict(fissures=[dict(tier='lith', node='Test', expiry=end)])
            with patch('features.goal_engine.sources.collection_snapshot', return_value=catalog), \
                    patch('features.goal_engine.sources.relic_snapshot', return_value=relics), \
                    patch('features.goal_engine.sources._cached_category', return_value=[]):
                view = snapshot(engine, dict(masteryId='/Lotus/Volt'))
                group, = view['sales']
                self.assertEqual((group['choice'], group['price']), (choice,total))
                self.assertEqual({p['id']:p['quantity'] for p in group['parts']},
                                 {fix.barrel.game_ref:2, fix.blueprint.game_ref:1})
                self.assertEqual(view['sourceExpires'], end)
                self.assertTrue(next(i for i in view['items'] if i['id']==fix.barrel.game_ref)['relics'])
                engine._farm_world['fissures'][0]['expiry'] = end - 120
                expired = snapshot(engine, dict(masteryId='/Lotus/Volt'))
                self.assertFalse(next(i for i in expired['items'] if i['id']==fix.barrel.game_ref)['relics'])
                synced = datetime.strptime(engine.snapshot.synced_utc, '%Y-%m-%d %H:%M UTC').replace(tzinfo=timezone.utc)
                self.assertEqual(expired['sourceExpires'], (synced + MAX_INVENTORY_AGE).timestamp())
                views.append(view)
        engine.trade.publish.assert_not_called()
        engine.trade.my_orders.assert_not_called()
        subprocess.run(['node', str(Path(__file__).with_name('prime_deadlines.mjs'))],
                       input=json.dumps(views), text=True, check=True)
