"""One offline flow through the real sales ledger, bridge, finance and UI controller."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import RLock
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from core import Item, Snapshot
from electron_bridge import Engine
from features.goal_engine.ledger import GoalLedger
from features.sessions_events.book import SessionBook
from inventory_prices import InventoryPriceCache, PRICE_TTL
from sales_planner import ReserveBook, SaleStock
from trade_analytics import CostBasis
from trade_center import TradeJournal


class Goals(unittest.TestCase):
    def test_priority_cash_flow_and_restart(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            stamp = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
            ref = '/Lotus/Shared'
            part = Item('stack', 'Recipes', ref, 2, slug='shared', market_id='part',
                        tradable=True, name='Shared', name_en='Shared', name_ru='Чертёж')
            engine = Engine.__new__(Engine)
            engine.lock = RLock()
            engine.items = [part]
            engine.snapshot = Snapshot(None, None, stamp, [part], 1, fingerprint='proof')
            engine._sales_dirty = engine._restored_inventory = False
            engine._sales_changed_at = 0
            engine.catalog = [dict(id='part', slug='shared', i18n={'en': {'name':'Shared'}})]
            engine.price_cache = InventoryPriceCache(root/'prices.json')
            engine.price_cache.entries[engine.price_cache.key(part)] = dict(
                sell=17, timestamp=time.time()-PRICE_TTL-10)
            engine.trade = SimpleNamespace(connected=True, session_revision=1)
            engine.orders = [dict(id='active', itemId='part', type='sell', quantity=1, visible=False),
                             dict(id='buy', type='buy', quantity=2, platinum=5)]
            engine._goal_orders = (engine.orders, 1, time.time())
            original = deepcopy((engine.items, engine.orders))
            book = ReserveBook(root/'reserves.json')
            engine._sale_stock = lambda orders, **kw: SaleStock(deepcopy(engine.items), orders, [], book, **kw)
            recipe = dict(ingredients=[dict(id=ref, quantity=1)], output=1)
            catalog = dict(synced=stamp, items=[
                dict(id='/Lotus/'+name, name_en=name, name_ru=ru, kind='item', category='Warframes',
                     quantity=0, recipe=recipe, mastery=dict(status='unmastered'))
                for name, ru in [('WispPrime','Висп Прайм'), ('Volt','Вольт')]])
            catalog['items'].append(dict(id=ref, kind='blueprint', category='Recipes', quantity=2,
                                         name_en='Shared', name_ru='Чертёж'))

            def restart():
                engine.journal = TradeJournal(root/'journal.json')
                engine.sessions = SessionBook(root/'sessions.json', engine.journal, CostBasis(root/'costs.json'))
                engine.goal_ledger = GoalLedger(root/'goals.json')

            restart()
            journal = engine.journal
            journal.add('inquiry', event_id='whisper', direction='sell', price=100)
            journal.add('wfm_changed', event_id='listing', direction='sell', price=900)
            journal.add('game_trade', status='pending', event_id='draft', direction='sell', price=500)
            journal.add('game_trade', event_id='one', direction='sell', price=100)
            journal.add('game_trade', event_id='two', direction='buy', price=20)
            with patch('features.goal_engine.sources.collection_snapshot', return_value=catalog), \
                    patch('features.goal_engine.sources._cached_category', return_value=[]):
                def refresh(**kwargs):
                    return engine.dispatch('goal_snapshot', dict(masteryId='/Lotus/Volt', **kwargs))

                first = refresh()
                shared = next(i for i in first['items'] if i['id'] == ref)
                self.assertEqual((shared['listed'], shared['free'], shared['stale']), (1, 1, True))
                self.assertEqual(first['buyCommitment'], 10)
                restart()
                engine.journal.add('game_trade', event_id='one', direction='sell', price=100)
                second = refresh()
                self.assertEqual(first['finance'], second['finance'])
                refresh(moneyPaused=True)
                engine.journal.add('game_trade', event_id='paused', direction='sell', price=5)
                restart()
                self.assertEqual(refresh(moneyPaused=False)['finance'], first['finance'])
                engine._goal_orders = (engine.orders, 1, time.time()-301)
                expired = refresh()
                self.assertIsNone(next(i for i in expired['items'] if i['id'] == ref)['free'])
                self.assertIsNone(expired['buyCommitment'])
                self.assertFalse(expired['sales'])
                self.assertEqual((engine.items, engine.orders), original)
                self.assertFalse((root/'reserves.json').exists())
                subprocess.run(['node', str(Path(__file__).with_name('scenario.mjs'))],
                               input=json.dumps([first,second]), text=True, check=True)
