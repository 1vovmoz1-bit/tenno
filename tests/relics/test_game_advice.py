from threading import RLock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from game_advice import recommend
from relic_planner_v2 import build_snapshot


class SelectionAdvice(TestCase):
    def setUp(self):
        rewards = [dict(name_en='Prime Part', slug='part', chance=70, ducats=15),
                   dict(name_en='Prime Blueprint', slug='blueprint', chance=30, ducats=45)]
        tables = [dict(tier='Lith', code='A1', state='Intact', rewards=rewards),
                  dict(tier='Lith', code='A1', state='Radiant', rewards=[
                      dict(rewards[1], chance=100)]),
                  dict(tier='Neo', code='S2', state='Intact', rewards=[dict(rewards[1], chance=100)])]
        self.data = build_snapshot(contents=tables, now=1000, price_ttl=30,
                                   market={'part': dict(sell=5, checked=980),
                                           'blueprint': dict(sell=15, checked=990)})
        self.data.update(revision=1, inventory=[dict(id='Lith A1', state='Intact', quantity=3)],
                         context={'part': dict(owned=0, need=1, equipment='Prime',
                                               mastery='unmastered', built=False)})
        self.engine = SimpleNamespace(lock=RLock(), _relic_revision=1, _restored_inventory=False, _sales_dirty=False,
                                      snapshot=SimpleNamespace(verified_for_trading=True),
                                      relic_snapshot=Mock(return_value=self.data))
        clock = patch('game_advice.time.time', return_value=1000)
        self.time = clock.start()
        self.addCleanup(clock.stop)

    def test_exact_owned_grade_and_confirmed_context_only(self):
        rows = recommend(self.engine)
        self.assertEqual(len(rows), 4)
        self.assertTrue(all('Lith A1 · Нетронутая ×3' in r['value'] for r in rows))
        self.assertIn('8.0 пл.', rows[0]['value'])
        self.assertIn('24.0 дук.', rows[1]['value'])
        self.assertIn('Prime Part 70%', rows[2]['value'])
        self.engine.relic_snapshot.assert_called_once_with({'advice': True})

    def test_cache_expires_with_quote_and_invalidates_by_revision(self):
        rows = recommend(self.engine)
        rows[0]['label'] = 'edited'
        self.assertEqual(recommend(self.engine)[0]['label'], 'Платина')
        self.assertEqual(self.engine.relic_snapshot.call_count, 1)
        self.time.return_value = 1010
        self.assertEqual(recommend(self.engine)[0]['label'], 'Дукаты')
        self.data['revision'] = self.engine._relic_revision = 2
        self.data['context']['part']['owned'] = None
        self.data['tables'][0]['rewards'][0]['ducats'] = None
        self.assertEqual(recommend(self.engine), [])
        self.assertEqual(self.engine.relic_snapshot.call_count, 3)

    def test_unverified_empty_or_changed_snapshot(self):
        self.engine.snapshot.verified_for_trading = False
        self.assertEqual(recommend(self.engine), [])
        self.engine.relic_snapshot.assert_not_called()
        self.engine.snapshot.verified_for_trading = True
        self.data['revision'] = 0
        self.assertEqual(recommend(self.engine), [])
        self.data['revision'] = 1
        self.data['inventory'][0]['quantity'] = 0
        self.assertEqual(recommend(self.engine), [])

    def test_stale_inventory_cannot_recommend_even_with_hot_cache(self):
        self.assertTrue(recommend(self.engine))
        self.engine._sales_dirty = True
        self.assertEqual(recommend(self.engine), [])
        self.engine._sales_dirty = False
        self.engine._restored_inventory = True
        self.assertEqual(recommend(self.engine), [])
        self.engine._restored_inventory = False
        self.engine._relic_revision = self.data['revision'] = 2
        def invalidate(*args):
            self.engine._sales_dirty = True
            return self.data
        self.engine.relic_snapshot.side_effect = invalidate
        self.assertEqual(recommend(self.engine), [])

    def test_partial_distribution_or_stale_quote(self):
        self.data['tables'][0]['rewards'][0]['chance'] = 69
        self.assertEqual(recommend(self.engine), [])
        self.data['revision'] = self.engine._relic_revision = 2
        self.data['tables'][0]['rewards'][0]['chance'] = 70
        self.data['prices']['part']['stale'] = True
        self.data['context']['part']['mastery'] = 'unknown'
        self.assertEqual([r['label'] for r in recommend(self.engine)], ['Дукаты', 'Не хватает в наборе'])
