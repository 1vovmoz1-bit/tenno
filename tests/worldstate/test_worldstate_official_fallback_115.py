"""Regression tests: WFCD outage -> official raw Warframe data without fake timers."""
import io
import json
import time
import unittest
import urllib.error

from world_events import (
    OFFICIAL_WORLDSTATE_URLS, WORLDSTATE_URL, WorldstateUnavailable,
    _official_to_wfcd, fetch_worldstate,
)

class Response(io.BytesIO):
    def __enter__(self):
        return self
    def __exit__(self, *args):
        self.close()


def raw_world(now):
    return {
        'Time': int(now),
        'SyndicateMissions': [
            {'Tag': 'OtherSyndicate', 'Activation': {'$date': {'$numberLong': str(int((now-100)*1000))}}},
            {'Tag': 'CetusSyndicate', 'Activation': {'$date': {'$numberLong': str(int((now-2000)*1000))}}},
        ],
        'ActiveMissions': [
            {'Modifier': 'VoidT1', 'MissionType': 'MT_CAPTURE', 'Node': 'SolNode42',
             'Activation': {'$date': {'$numberLong': str(int((now-200)*1000))}},
             'Expiry': {'$date': {'$numberLong': str(int((now+2000)*1000))}},
             '_id': {'$oid': '123abc'}},
            {'Modifier': 'VoidT3', 'Node': 'SolNode50', 'Expiry': {'$date': {'$numberLong': str(int((now-50)*1000))}}},
        ],
        'VoidTraders': [{
            'Activation': {'$date': {'$numberLong': str(int((now-600)*1000))}},
            'Expiry': {'$date': {'$numberLong': str(int((now+5000)*1000))}},
            'Node': 'SolNode3',
        }],
    }


class OfficialFallbackTests(unittest.TestCase):
    def test_all_wfcd_404_recovers_verified_official_worldstate(self):
        now=1760379600.0
        calls=[]
        def opener(req, timeout):
            url=req.full_url
            calls.append(url)
            if url.startswith(WORLDSTATE_URL):
                raise urllib.error.HTTPError(url,404,'Not found',None,None)
            self.assertIn(url, OFFICIAL_WORLDSTATE_URLS)
            return Response(json.dumps(raw_world(now)).encode())
        cycles,fissures=fetch_worldstate(now=now,opener=opener)
        keyed={x.key:x for x in cycles}
        self.assertEqual(set(('earth','cetus','vallis','cambion','baro'))-set(keyed),set())
        self.assertEqual(keyed['cetus'].state,'День')
        self.assertAlmostEqual(keyed['cetus'].expiry,now+4000,delta=1)
        self.assertIn('Расчёт',keyed['earth'].subtitle)
        self.assertIn('Расчёт',keyed['vallis'].subtitle)
        self.assertEqual(keyed['cambion'].state,'Фэсс')
        self.assertEqual(len(fissures),1)
        self.assertEqual((fissures[0].tier,fissures[0].mission,fissures[0].node),
                         ('Лит','Захват','Helene (Сатурн)'))
        self.assertIn(OFFICIAL_WORLDSTATE_URLS[0],calls)

    def test_if_primary_official_mirror_fails_second_one_used(self):
        now=1760379600.0
        calls=[]
        def opener(req,timeout):
            url=req.full_url; calls.append(url)
            if url.startswith(WORLDSTATE_URL) or url==OFFICIAL_WORLDSTATE_URLS[0]:
                raise urllib.error.HTTPError(url,404,'Not found',None,None)
            return Response(json.dumps(raw_world(now)).encode())
        cycles,_=fetch_worldstate(now=now,opener=opener)
        self.assertTrue(cycles)
        self.assertIn(OFFICIAL_WORLDSTATE_URLS[1],calls)

    def test_old_official_response_is_rejected_no_fabricated_cycle(self):
        now=1760379600.0
        def opener(req,timeout):
            if req.full_url.startswith(WORLDSTATE_URL):
                raise urllib.error.HTTPError(req.full_url,404,'Not found',None,None)
            return Response(json.dumps(raw_world(now-86400)).encode())
        with self.assertRaises(WorldstateUnavailable):
            fetch_worldstate(now=now,opener=opener)

    def test_missing_cetus_anchor_does_not_invent_deimos(self):
        now=1760379600.0
        raw=raw_world(now)
        raw['SyndicateMissions']=[]
        payload=_official_to_wfcd(raw,now)
        self.assertNotIn('cetusCycle',payload)
        self.assertNotIn('cambionCycle',payload)
        from world_events import normalize
        cycles,_=normalize(payload)
        self.assertNotIn('cambion',{e.key for e in cycles})

    def test_no_arbitrary_urls_are_allowed(self):
        from world_events import _read_official_json
        with self.assertRaises(ValueError):
            _read_official_json('https://example.com/', lambda request, timeout: None, 1)

if __name__=='__main__':
    unittest.main()
