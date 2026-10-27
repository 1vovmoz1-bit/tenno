"""Integration safety checks for simultaneous relic and Requiem changes."""
from dataclasses import dataclass
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from core import Item
from electron_bridge import Engine
from relic_scanner import RewardMatch

REFERENCE = '/Lotus/Upgrades/Mods/Immortal/ImmortalOneMod'


class CombinedBridgeTests(TestCase):
    def test_inventory_eligibility_and_reward_slot_payload_survive_together(self):
        app = Engine.__new__(Engine)
        app.metadata = {}
        app.market_by_id = {}
        app.market_by_slug = {}
        app._art_index_source = app.metadata
        app._art_index = {}
        app.snapshot = SimpleNamespace(verified_for_trading=True)
        app.relic_prices = SimpleNamespace(snapshot=lambda slug: {'sell': 8})

        requiem = Item(
            key='requiem-test', source='RawUpgrades', game_ref=REFERENCE,
            quantity=4, rank=0, charges=3, slug='jahuu',
            market_id='verified-market-id', name='Jahu',
        )
        with patch('electron_bridge.inventory_art_candidates', return_value=[]):
            row = Engine._row(app, requiem)
        self.assertEqual(row['category'], 'requiem')
        self.assertTrue(row['publish_eligible'])
        self.assertEqual(row['charges'], 3)

        reward = Engine._relic_match_rows(
            app, [RewardMatch(raw='Jahu', slug='jahuu', name='Jahu'),
                  RewardMatch(raw='', problem='Unknown')])
        self.assertEqual([r['slot'] for r in reward], [0, 1])
        self.assertEqual(reward[0]['market'], {'sell': 8})
        self.assertIsNone(reward[1].get('imageKey'))

    def test_unknown_charges_warn_without_fabricating_value(self):
        app = Engine.__new__(Engine)
        app.metadata = {}
        app.market_by_id = {}
        app.market_by_slug = {}
        app._art_index_source = app.metadata
        app._art_index = {}
        app.snapshot = SimpleNamespace(verified_for_trading=True)
        requiem = Item(key='test', source='Upgrades', game_ref=REFERENCE,
                       quantity=1, rank=None, charges=None, slug='jahuu',
                       market_id='verified-market-id', name='Jahu')
        with patch('electron_bridge.inventory_art_candidates', return_value=[]):
            row = Engine._row(app, requiem)
        self.assertTrue(row['publish_eligible'])
        self.assertIsNone(row['charges'])
