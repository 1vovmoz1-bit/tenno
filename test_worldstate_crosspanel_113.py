"""Live-worldstate recovery and the actual events-table data contract (offline)."""
import io
import json
import time
import unittest
import urllib.error
from dataclasses import asdict
from world_events import normalize, fetch_worldstate

class Response(io.BytesIO):
    def __enter__(self):return self
    def __exit__(self,*args):self.close()

class WorldstateCrossPanelTests(unittest.TestCase):
    def test_partial_response_with_null_fissures_keeps_cycles(self):
        cycles,fissures=normalize({'earthCycle':{'isDay':True,'expiry':2000},'fissures':None})
        self.assertEqual([x.key for x in cycles],['earth'])
        self.assertEqual(fissures,[])

    def test_fissure_has_all_three_ui_fields(self):
        _,fissures=normalize({'fissures':[{'id':'A','tier':'Lith','missionType':'Capture','node':'Hellas (Mars)','expiry':20000}]})
        self.assertEqual(len(fissures),1)
        row=asdict(fissures[0])
        self.assertEqual(row['tier'],'Лит')
        self.assertEqual(row['mission'],'Захват')
        self.assertIn('Марс',row['node'])
        self.assertEqual(row['expiry'],20000)

    def test_partial_success_recovers_cycles_and_fissures(self):
        now=time.time()
        seen=[]
        full={'earthCycle':{'isDay':True,'expiry':now+1500}}
        fixes={
          'cetusCycle':{'isDay':False,'expiry':now+600},
          'vallisCycle':{'isWarm':False,'expiry':now+1300},
          'cambionCycle':{'state':'vome','expiry':now+600},
          'fissures':[{'id':'A','tier':'Neo','node':'Neso (Neptune)',
                       'missionType':'Rescue','expiry':now+3500}]
        }
        def opener(req,timeout):
            name=req.full_url.rsplit('/',1)[-1]
            seen.append(name)
            if name=='pc':return Response(json.dumps(full).encode())
            if name in fixes:return Response(json.dumps(fixes[name]).encode())
            raise AssertionError(name)
        cycles, fissures=fetch_worldstate(opener=opener,now=now,refresh_expired=True,refresh_missing_fissures=True)
        self.assertEqual({e.key:e.state for e in cycles},
                         {'earth':'День','cetus':'Ночь','vallis':'Холод','cambion':'Вом'})
        self.assertEqual(fissures[0].tier,'Нео')
        self.assertEqual(fissures[0].mission,'Спасение')
        self.assertEqual(set(seen),{'pc','cetusCycle','vallisCycle','cambionCycle','fissures'})

    def test_bad_single_field_does_not_erase_good_root(self):
        now=time.time()
        root={'earthCycle':{'isDay':True,'expiry':now+1800},
              'cetusCycle':{'isDay':False,'expiry':now+500},
              'vallisCycle':{'state':'cold','expiry':now-2},
              'cambionCycle':{'state':'vome','expiry':now+500},
              'fissures':[]}
        def opener(req,timeout):
            name=req.full_url.rsplit('/',1)[-1]
            if name=='pc':return Response(json.dumps(root).encode())
            raise urllib.error.HTTPError(req.full_url,404,'Not found',None,None)
        cycles,_=fetch_worldstate(opener=opener,now=now,refresh_expired=True)
        self.assertEqual([e.key for e in cycles],['earth','cetus','vallis','cambion'])
        self.assertEqual(cycles[0].state,'День')
        self.assertTrue(cycles[0].expiry>now)

if __name__=='__main__':unittest.main()
