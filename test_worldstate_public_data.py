"""Regression checks using fields observed on DE and WFCD on 2026-12-30."""
import json
import unittest

from world_events import (
    _mission_name, _node, _official_to_wfcd, _validated_node_catalog,
    normalize, utc_timestamp,
)


class PublicWorldstateTests(unittest.TestCase):
    def test_partial_wfcd_snapshot_keeps_other_verified_deadlines(self):
        from world_events import _missing_world_data, _restore_world_data

        now = 1798655208
        primary = normalize({
            'earthCycle': {'isDay': True, 'expiry': 1798660800.424},
            'cetusCycle': {'isDay': True, 'expiry': 1798657800},
            'vallisCycle': {'isWarm': False, 'expiry': now},
            'cambionCycle': {'state': 'fass', 'expiry': 1798657800},
        }, now=now)
        missing = _missing_world_data(primary, now, include_fissures=False)
        self.assertEqual(missing, {'vallis'})
        official = _official_to_wfcd({'Time': 1798654516, 'ActiveMissions': []}, now)
        cycles, _ = _restore_world_data(primary, official, missing, now)
        events = {e.key: e for e in cycles}
        self.assertEqual((events['vallis'].state, events['vallis'].expiry), ('Тепло', now+400))
        self.assertEqual(events['earth'].expiry, 1798660800.424)
        self.assertEqual(events['cambion'].state, 'Фэсс')

    def test_only_active_fissures_reach_farm_and_overlay(self):
        payload = {'fissures': [{
            'node': 'Tamu (Kuva Fortress)', 'tier': 'Requiem', 'missionType': 'Disruption',
            'activation': '2026-12-30T16:17:02.731Z', 'expiry': '2026-12-30T18:16:07.878Z',
        }]}
        start = utc_timestamp(payload['fissures'][0]['activation'])
        end = utc_timestamp(payload['fissures'][0]['expiry'])
        self.assertEqual(normalize(payload, now=start-1)[1], [])
        self.assertEqual(len(normalize(payload, now=start)[1]), 1)
        self.assertEqual(normalize(payload, now=end)[1], [])

    def test_prime_vault_deadline_survives_official_fallback(self):
        now = 1798654245
        raw = {'Time': 1798654192, 'ActiveMissions': [], 'PrimeVaultTraders': [
            {'Activation': 1795719600000, 'Expiry': 1799349600000, 'Node': 'TradeHUB1'},
        ]}
        cycles, _ = normalize(_official_to_wfcd(raw, now))
        self.assertEqual([e.expiry for e in cycles if e.key == 'resurgence'], [1799349600])

    def test_official_schedule_matches_wfcd_deadlines(self):
        now = 1798654245
        raw = {'Time': 1798654192, 'SyndicateMissions': [{
            'Tag': 'CetusSyndicate', 'Activation': 1798651802.075,
            'Expiry': 1798660800.949,
        }]}
        cycles, _ = normalize(_official_to_wfcd(raw, now))
        deadlines = {event.key: (event.state, event.expiry) for event in cycles}
        self.assertEqual(deadlines, {
            'earth': ('День', 1798660800), 'cetus': ('День', 1798657800),
            'cambion': ('Фэсс', 1798657800), 'vallis': ('Холод', 1798655208),
        })

    def test_vallis_phase_at_each_boundary(self):
        warm_start = utc_timestamp('2026-12-30T18:26:48Z')
        for offset, warm, end in [(-1, False, 0), (0, True, 400),
                                  (399, True, 400), (400, False, 1600)]:
            now = warm_start + offset
            with self.subTest(offset=offset):
                event = _official_to_wfcd({'Time': now, 'ActiveMissions': []}, now)['vallisCycle']
                self.assertEqual((event['isWarm'], event['expiry']), (warm, warm_start + end))

    def test_tau_nodes_and_missions_match_both_feeds(self):
        from world_events import _TAU_NODES
        self.assertEqual(_TAU_NODES['TauNode124'], 'Выживание (Форнакс)')
        self.assertEqual(_TAU_NODES['TauNode156'], 'Basalt (Перита)')
        self.assertEqual(_node('Basalt (Perita)'), 'Basalt (Перита)')
        for raw in ['MT_CONVOY_DEFENSE', 'Convoy_defense']:
            self.assertEqual(_mission_name(raw), 'Конвой')
        self.assertEqual(_mission_name('Assault'), 'Штурм')
        self.assertEqual(_mission_name('Hive'), 'Улей')
        self.assertEqual(_mission_name('MT_UNMAPPED'), 'Неизвестная миссия')

    def test_official_void_storm_retains_time_and_identity(self):
        now = 1798654245
        storm = {'_id': {'$oid': '6b3533e3539050940607cbf5'}, 'Node': 'CrewBattleNode535',
                 'Activation': 1798651203.355, 'Expiry': 1798656603.355, 'ActiveMissionTier': 'VoidT2'}
        raw = {'Time': 1798654192, 'ActiveMissions': [], 'VoidStorms': [storm]}
        adapted = _official_to_wfcd(raw, now)
        self.assertEqual(len(adapted['fissures']), 1)
        self.assertTrue(adapted['fissures'][0]['isStorm'])
        self.assertEqual(adapted['fissures'][0]['id'], storm['_id']['$oid'])
        self.assertEqual(adapted['fissures'][0]['expiry'], storm['Expiry'])
        self.assertIsNone(adapted['fissures'][0]['isHard'])
        _, events = normalize({'fissures': [{'isStorm': True, 'missionType': 'Skirmish',
                                             'node': 'Vand Cluster (Saturn)', 'tier': 'Meso'}]})
        self.assertEqual(events[0].mission, 'Буря Бездны · Стычка')

    def test_catalog_survives_disk_round_trip(self):
        nodes = {'SettlementNode1': {'value': 'Roche (Фобос)'},
                 'CrewBattleNode535': {'value': 'Кластер Ванд (Сатурн)'},
                 'SolNode3': {'value': 'Cordelia (Уран)'}}
        catalog = _validated_node_catalog(nodes)
        self.assertEqual(set(catalog), set(nodes))
        self.assertEqual(_validated_node_catalog(json.loads(json.dumps(catalog))), catalog)
