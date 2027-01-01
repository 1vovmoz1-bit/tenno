import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from core import Snapshot
from electron_bridge import Engine
from prime_sets import PrimeSetCatalog


class RewardContext(unittest.TestCase):
    def test_exact_counts_duplicate_requirements_unknown_sections_and_no_network(self):
        stock = Snapshot(None, None, '', [], 0, collection_sections={'MiscItems','Recipes'},
                         collection_quantities={'/lotus/a': 1})
        rows = [dict(id='set',slug='wisp_prime_set',setParts=['a','b'],setRoot=True,
                     i18n={'en':{'name':'Wisp Prime Set'}}),
                dict(id='a',slug='part_a',gameRef='/Lotus/A',quantityInSet=2),
                dict(id='b',slug='part_b',gameRef='/Lotus/B',quantityInSet=1)]
        cache = object.__new__(PrimeSetCatalog)
        cache._entries = {}
        engine = SimpleNamespace(lock=threading.RLock(),catalog=rows,items=[],snapshot=stock,_prime_sets=cache)
        args = dict(reward_slugs=['part_a','part_b'],equipment=True)
        item = dict(kind='item',id='w',name_en='Wisp Prime',owned=False,mastery=dict(status='unmastered'))
        with patch('features.collection_crafting.projection.collection_snapshot', return_value={'items':[item]}) as read:
            reply = Engine.relic_snapshot(engine,args)
            read.assert_called_once_with(engine,local_only=True)
            self.assertEqual(reply['part_a']['equipment'],'w')
            self.assertEqual(reply['part_a']['have'],1)
            self.assertEqual(reply['part_b']['owned'],0)
            self.assertEqual(reply['part_b']['total'],3)
        stock.collection_sections.clear()
        args['equipment'] = False
        reply = Engine.relic_snapshot(engine,args)
        self.assertIsNone(reply['part_b']['owned'])
        self.assertIsNone(reply['part_a']['have'])
        with self.assertRaises(ValueError):
            Engine.relic_snapshot(engine,{'reward_slugs':['a']*5})
