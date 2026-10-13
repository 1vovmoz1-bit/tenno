"""Focused, offline regression tests for cycles during WFCD HTTP 404 outages."""
import io
import json
import time
import unittest
import urllib.error
from world_events import fetch_worldstate, WorldstateUnavailable, normalize


class Response(io.BytesIO):
    def __enter__(self):return self
    def __exit__(self,*args):self.close()


def failing(code=404):
    raise urllib.error.HTTPError('https://api.warframestat.us/pc', code, 'Not Found', None, None)


class WorldstateFallbackTests(unittest.TestCase):
    def test_full_worldstate_404_independent_cycle_fields_recover(self):
        now=time.time()
        calls=[]
        fields={
            'earthCycle':{'isDay':True,'expiry':now+1800},
            'cetusCycle':{'isDay':False,'expiry':now+250},
            'vallisCycle':{'state':'cold','expiry':now+700},
            'cambionCycle':{'state':'fass','expiry':now+2100},
        }
        def opener(req,timeout):
            url=req.full_url;calls.append(url)
            if url.endswith('/pc'):return failing()
            field=url.rsplit('/',1)[-1]
            if field in fields:return Response(json.dumps(fields[field]).encode())
            return failing()
        cycles,fissures=fetch_worldstate(opener=opener,now=now)
        self.assertEqual({c.key:c.state for c in cycles},
                         {'earth':'День','cetus':'Ночь','vallis':'Холод','cambion':'Фэсс'})
        self.assertEqual(fissures,[])
        self.assertTrue(any('/pc/vallisCycle' in x for x in calls))

    def test_stale_vallis_refresh_preserves_other_circles(self):
        now=time.time()
        full={
            'earthCycle':{'isDay':True,'expiry':now+3500},
            'cetusCycle':{'isDay':True,'expiry':now+800},
            'vallisCycle':{'isWarm':False,'expiry':now-10},
            'cambionCycle':{'state':'vome','expiry':now+2500},
        }
        urls=[]
        def opener(req,timeout):
            urls.append(req.full_url)
            if req.full_url.endswith('/pc'):return Response(json.dumps(full).encode())
            if req.full_url.endswith('vallisCycle'):
                return Response(json.dumps({'state':'warm','expiry':now+390}).encode())
            raise AssertionError('Only stale Vallis should be refetched')
        cycles,_=fetch_worldstate(opener=opener,now=now,refresh_expired=True)
        self.assertEqual([c.state for c in cycles],['День','День','Тепло','Вом'])
        self.assertEqual(len(urls),2)
        self.assertGreater(cycles[2].expiry,now)

    def test_unknown_deimos_phase_uses_verified_synced_cetus(self):
        now=time.time()
        sample={
            'cetusCycle':{'isDay':False,'expiry':now+1550},
            'cambionCycle':{'active':True,'expiry':now+1550},
        }
        events,_=normalize(sample)
        deimos=next(e for e in events if e.key=='cambion')
        self.assertEqual(deimos.state,'Вом')
        self.assertIn('Цетуса',deimos.subtitle)
        self.assertEqual(deimos.expiry,sample['cetusCycle']['expiry'])
        sample['cetusCycle']['isDay']=True
        self.assertEqual(next(e for e in normalize(sample)[0] if e.key=='cambion').state,'Фэсс')

    def test_missing_deimos_cycle_uses_cetus_not_a_guessed_timestamp(self):
        now=time.time()
        sample={'cetusCycle':{'isDay':True,'expiry':now+1250}}
        events,_=normalize(sample)
        derived=next(e for e in events if e.key=='cambion')
        self.assertEqual(derived.state,'Фэсс')
        self.assertEqual(derived.expiry,sample['cetusCycle']['expiry'])

    def test_conflicting_cycle_deadlines_do_not_invent_deimos_phase(self):
        now=time.time()
        sample={'cetusCycle':{'isDay':True,'expiry':now+200},
                'cambionCycle':{'active':True,'expiry':now+1400}}
        deimos=next(e for e in normalize(sample)[0] if e.key=='cambion')
        self.assertEqual(deimos.state,'Нет данных')
        sample['cambionCycle']['state']='vome'
        self.assertEqual(next(e for e in normalize(sample)[0] if e.key=='cambion').state,'Вом')

    def test_full_worldstate_unknown_deimos_refreshes_only_deimos(self):
        now=time.time()
        data={'earthCycle':{'isDay':True,'expiry':now+1000},
              'cetusCycle':{'isDay':False,'expiry':now+800},
              'vallisCycle':{'isWarm':True,'expiry':now+1300},
              'cambionCycle':{'active':True,'expiry':now+850}}
        requests=[]
        def opener(req,timeout):
            requests.append(req.full_url)
            if req.full_url.endswith('/pc'):
                return Response(json.dumps(data).encode())
            if req.full_url.endswith('cambionCycle'):
                return Response(json.dumps({'state':'vome','expiry':now+850}).encode())
            raise AssertionError('Only unknown Deimos phase should be refetched')
        result,_=fetch_worldstate(opener=opener,now=now,refresh_expired=True)
        self.assertEqual(next(e for e in result if e.key=='cambion').state,'Вом')
        self.assertEqual(len(requests),2)

    def test_404_all_endpoints_clear_error(self):
        with self.assertRaisesRegex(WorldstateUnavailable,'HTTP 404'):
            fetch_worldstate(opener=lambda req,timeout:failing())

    def test_state_only_vallis_without_iswarm(self):
        events,_=normalize({'vallisCycle':{'state':'warm','expiry':time.time()+100}})
        self.assertEqual(events[0].state,'Тепло')
        events,_=normalize({'vallisCycle':{'state':'cold','expiry':time.time()+100}})
        self.assertEqual(events[0].state,'Холод')

    def test_wrong_vallis_data_must_not_invent_phase(self):
        events,_=normalize({'vallisCycle':{'active':'??','expiry':time.time()+100}})
        self.assertEqual(events[0].state,'Нет данных')


if __name__=='__main__':unittest.main()
