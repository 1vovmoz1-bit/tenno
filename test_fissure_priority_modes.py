"""Regression: visible fissure difficulty and user-priority order.

Server flags must not be fabricated, and reward expiry retains its true UTC.
"""
import unittest
from world_events import normalize, _official_to_wfcd


class FissurePriorityModesTests(unittest.TestCase):
    def test_requiem_then_omnia_then_other_tiers_even_with_shorter_expiry(self):
        rows = [
            {'id': 'lith', 'tier': 'Lith', 'missionType': 'Capture', 'node': 'Earth',
             'expiry': 2_000_000_100, 'isHard': False},
            {'id': 'om-late', 'tier': 'Omnia', 'missionType': 'Survival', 'node': 'Lua',
             'expiry': 2_000_000_500, 'isHard': True},
            {'id': 'req-late', 'tier': 'Requiem', 'missionType': 'Defense',
             'node': 'Kuva Fortress', 'expiry': 2_000_000_600, 'isHard': False},
            {'id': 'axi', 'tier': 'Axi', 'missionType': 'Spy', 'node': 'Sedna',
             'expiry': 2_000_000_250, 'isHard': True},
            {'id': 'req-first', 'tier': 'Requiem', 'missionType': 'Capture',
             'node': 'Mars', 'expiry': 2_000_000_300, 'isHard': True},
            {'id': 'om-first', 'tier': 'Omnia', 'missionType': 'Capture',
             'node': 'Pluto', 'expiry': 2_000_000_450, 'isHard': False},
            {'id': 'neo', 'tier': 'Neo', 'missionType': 'Survival',
             'node': 'Venus', 'expiry': 2_000_000_150, 'isHard': False},
            {'id': 'meso', 'tier': 'Meso', 'missionType': 'Defense',
             'node': 'Jupiter', 'expiry': 2_000_000_120, 'isHard': False},
        ]
        _, fissures = normalize({'fissures': rows})
        self.assertEqual([x.identity for x in fissures], [
            'req-first', 'req-late', 'om-first', 'om-late',
            'lith', 'meso', 'neo', 'axi'
        ])
        self.assertEqual([x.expiry for x in fissures],
                         [r['expiry'] for r in [
                             rows[4], rows[2], rows[5], rows[1],
                             rows[0], rows[7], rows[6], rows[3]]])
        self.assertEqual(fissures[0].is_hard, True)
        self.assertEqual(fissures[1].is_hard, False)
        self.assertEqual(fissures[3].is_hard, True)
        self.assertIn('Стальной путь', fissures[0].subtitle)

    def test_missing_or_incorrect_hard_flag_remains_unknown(self):
        _, fissures = normalize({'fissures': [
            {'id': 'not-specified', 'tier': 'Requiem', 'expiry': 2_000_000_100},
            {'id': 'wrong-type', 'tier': 'Omnia', 'isHard': 'false',
             'expiry': 2_000_000_300},
            {'id': 'normal', 'tier': 'Lith', 'isHard': False,
             'expiry': 2_000_000_250}
        ]})
        self.assertEqual([f.is_hard for f in fissures], [None, None, False])
        self.assertNotIn('Стальной путь', fissures[1].subtitle)

    def test_official_raw_hard_is_preserved_without_guessing_absent_flag(self):
        now = 2_000_000_000
        raw = {
            'Time': now,
            'ActiveMissions': [
                {'_id': {'$oid': 'raw-steel'}, 'Modifier': 'VoidT5',
                 'Node': 'SolNode742', 'MissionType': 'MT_DEFENSE',
                 'Hard': True, 'Expiry': now + 900},
                {'_id': {'$oid': 'raw-normal'}, 'Modifier': 'VoidT6',
                 'Node': 'SolNode230', 'MissionType': 'MT_SURVIVAL',
                 'Hard': False, 'Expiry': now + 700},
                {'_id': {'$oid': 'raw-unknown'}, 'Modifier': 'VoidT1',
                 'Node': 'SolNode400', 'MissionType': 'MT_CAPTURE',
                 'Expiry': now + 300}
            ]
        }
        adapted = _official_to_wfcd(raw, now)
        self.assertEqual([x['isHard'] for x in adapted['fissures']],
                         [True, False, None])
        _, fissures = normalize(adapted)
        self.assertEqual([x.identity for x in fissures],
                         ['raw-steel', 'raw-normal', 'raw-unknown'])
        self.assertEqual([x.is_hard for x in fissures], [True, False, None])


if __name__ == '__main__':
    unittest.main()
