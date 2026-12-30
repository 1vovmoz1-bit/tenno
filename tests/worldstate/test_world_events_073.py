"""Offline worldstate adapter tests; no account, clock or internet required."""
import io
import json
import unittest
from unittest.mock import Mock
from world_events import Event, ChangeWatcher, normalize, remaining, utc_timestamp, fetch_worldstate

EXAMPLE = {
 'earthCycle': {'isDay':True,'expiry':'2026-10-11T17:00:00Z'},
 'cetusCycle': {'isDay':False,'expiry':'2026-10-11T17:15:00Z'},
 'vallisCycle': {'isWarm':True,'expiry':'2026-10-11T17:45:00Z'},
 'cambionCycle': {'active':'vome','expiry':'2026-10-11T17:12:00Z'},
 'voidTrader': {'active': False, 'activation':'2026-10-13T17:00:00Z', 'location':'Kronia Relay, Saturn'},
 'vaultTrader': {'character':'Prime Resurgence', 'expiry':'2026-10-20T00:00:00Z'},
 'fissures':[
   {'id':'A','tier':'Requiem','node':'Ker (Ceres)','missionType':'Sabotage',
    'expiry':'2026-10-11T17:24:00Z','isStorm':False},
   {'id':'B','tier':'Axi','node':'E Gate (Venus)','missionType':'Extermination',
    'expiry':'2026-10-11T17:34:00Z','isHard':True},
   {'id':'C','tier':'Lith','expired':True},
 ]
}
class EventWorldstateTests(unittest.TestCase):
 def test_tau_node_display(self):
  from unittest.mock import patch
  from world_events import _node, _validated_node_catalog
  nodes = _validated_node_catalog({'TauNode155': {'value': 'Test (Lua)'}})
  with patch('world_events._catalog_nodes', return_value=nodes), patch('world_events.log_world'):
   self.assertEqual(_node('TauNode155'), 'Test (Луа)')
   self.assertEqual(_node('TauNode999'), 'Локация не определена')

 def test_parse_cycles_and_russian_labels(self):
  cycles,fissures=normalize(EXAMPLE)
  self.assertEqual([(x.key,x.state) for x in cycles[:4]], [('earth','День'),('cetus','Ночь'),('vallis','Тепло'),('cambion','Вом')])
  self.assertEqual(cycles[4].state,'До прибытия Баро')
  self.assertEqual(len(fissures),2)
  self.assertEqual(fissures[0].name,'Реквием')
  self.assertIn('Диверсия',fissures[0].subtitle)
  self.assertIn('Церера',fissures[0].subtitle)
 def test_cambion_prefers_explicit_state_when_active_is_boolean(self):
  # A real WFCD variant exposes `active` as a boolean, not the phase name.
  sample={'cambionCycle': {'state':'vome','active':True,'expiry':'2026-10-13T07:00:00Z'}}
  cycles,_=normalize(sample)
  self.assertEqual(cycles[0].state,'Вом')
  self.assertAlmostEqual(cycles[0].expiry,utc_timestamp('2026-10-13T07:00:00Z'))
  sample['cambionCycle']['state']='FASS'
  self.assertEqual(normalize(sample)[0][0].state,'Фэсс')
 def test_cambion_legacy_active_fallback_and_unknown(self):
  self.assertEqual(normalize({'cambionCycle': {'active':'vome','expiry':'2026-10-13T07:00:00Z'}})[0][0].state,'Вом')
  sample={'cambionCycle': {'active':True,'expiry':'2026-10-13T07:00:00Z'}}
  self.assertEqual(normalize(sample)[0][0].state,'Нет данных')
  sample['cambionCycle']['state']='unknown'
  self.assertEqual(normalize(sample)[0][0].state,'Нет данных')
  sample['cambionCycle']['active']='fass'
  self.assertEqual(normalize(sample)[0][0].state,'Фэсс')
 def test_optional_sections_are_not_fabricated(self):
  self.assertEqual(normalize({}),([],[]))
  self.assertEqual(normalize({'fissures': []}),([],[]))
  with self.assertRaises(ValueError):normalize('not json')
 def test_expiry_utc_and_timer(self):
  timestamp=utc_timestamp('2026-10-11T17:00:00Z')
  self.assertEqual(remaining(timestamp, timestamp-65),'1 мин 05 с')
  self.assertEqual(remaining(timestamp,timestamp+1),'время истекло · ожидание сервера')
  self.assertEqual(remaining(None),'нет данных')
 def test_notifications_first_snapshot_silent_then_only_changes(self):
  monitor=ChangeWatcher()
  e1=Event('cetus','Цетус','День',1000,'cetus:day')
  e2=Event('cetus','Цетус','Ночь',2000,'cetus:night')
  f1=Event('fissure','Лит','Оборона',1300,'f1','fissure','Оборона · Земля')
  f2=Event('fissure','Акси','Спасение',1300,'f2','fissure','Спасение · Марс')
  options={'cetus':True, 'fissures':True}
  self.assertEqual(monitor.update([e1],[f1],options,5,now=600),[])
  result=monitor.update([e2],[f1,f2],options,5,now=700)
  self.assertEqual(len(result),2)
  self.assertEqual(monitor.update([e2],[f1,f2],options,5,now=710),[])
 def test_minutes_notification_is_deduplicated(self):
  monitor=ChangeWatcher();cycle=Event('earth','Земля','Ночь',1000,'night-1000')
  self.assertEqual(monitor.update([cycle],[],{'earth':True},5,now=650),[])
  self.assertEqual(len(monitor.update([cycle],[],{'earth':True},5,now=701)),1)
  self.assertEqual(monitor.update([cycle],[],{'earth':True},5,now=702),[])
 def test_no_disabled_notifications(self):
  monitor=ChangeWatcher()
  a=Event('earth','Земля','День',100,'day')
  b=Event('earth','Земля','Ночь',200,'night')
  monitor.update([a],[],{'earth':False},5,now=50)
  self.assertEqual(monitor.update([b],[],{'earth':False},5,now=130),[])
 def test_expired_state_is_not_infinite_loading(self):
  self.assertIn('время истекло', remaining(100, now=200))
 def test_fetch_with_fake_opener(self):
  payload=json.dumps(EXAMPLE).encode()
  class FakeResponse(io.BytesIO):
   def __enter__(self):return self
   def __exit__(self,*args):self.close()
  opener=Mock(return_value=FakeResponse(payload))
  cycles,fissures=fetch_worldstate(opener=opener)
  self.assertEqual(len(cycles),6)
  self.assertEqual(len(fissures),2)
  self.assertEqual(opener.call_args.kwargs['timeout'],9)

if __name__=='__main__':unittest.main()
