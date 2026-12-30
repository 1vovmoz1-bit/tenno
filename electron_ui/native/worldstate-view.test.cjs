'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const view=import('../src/worldstate-view.mjs');
const component=fs.readFileSync(path.join(__dirname,'../src/App.svelte'),'utf8');
test('long cycles tick every second until the verified deadline',async()=>{
  const {cycleCountdown}=await view;
  assert.equal(cycleCountdown(1798660800,1798654245),'1:49:15');
  assert.equal(cycleCountdown(1798660800,1798654246),'1:49:14');
  assert.equal(cycleCountdown(1798655208,1798654245),'16 мин 03 с');
  assert.equal(cycleCountdown(1798655208,1798655208),'—');
  assert.equal(cycleCountdown(1798655208.25,1798655208),'1 с');
});
test('schedule one refresh for the next future phase, ignoring expired or unknown cycles',async()=>{
  const {nextCycleExpiry}=await view;
  const cycles=[
    {key:'earth',state:'День',expiry:1798660800},
    {key:'cetus',state:'День',expiry:1798657800},
    {key:'cambion',state:'Фэсс',expiry:1798657800},
    {key:'vallis',state:'Холод',expiry:1798655208},
  ];
  assert.equal(nextCycleExpiry(cycles,1798654245),1798655208);
  assert.equal(nextCycleExpiry(cycles,1798655208),1798657800);
  assert.equal(nextCycleExpiry(cycles,1798657800),1798660800);
  assert.equal(nextCycleExpiry(cycles,1798660800),null);
  assert.equal(nextCycleExpiry([{key:'earth',state:'Нет данных',expiry:1798660800}],1798654245),null);
});
const exp=2000;
const old={cycles:[{key:'earth',name:'Земля',state:'Ночь',expiry:exp},{key:'cetus',name:'Цетус',state:'Ночь',expiry:exp}],fissures:[{identity:'f1',expiry:exp,tier:'Лит',mission:'Захват',node:'Марс'}]};
test('partial world snapshot preserves future verified values and fissures',async()=>{
  const {mergeWorldSnapshots}=await view;
  const next=mergeWorldSnapshots(old,{cycles:[{key:'earth',state:'День',expiry:400}],fissures:[]},1000);
  assert.equal(next.cycles.find(e=>e.key==='earth').state,'Ночь');
  assert.equal(next.cycles.find(e=>e.key==='cetus').state,'Ночь');
  assert.equal(next.fissures.length,1);
});
test('fresh worldstate replaces previous verified values',async()=>{
  const {mergeWorldSnapshots}=await view;
  const next=mergeWorldSnapshots(old,{cycles:[{key:'earth',state:'День',expiry:2400}],fissures:[{identity:'new',expiry:2300}]},1000);
  assert.equal(next.cycles.find(e=>e.key==='earth').state,'День');
  assert.equal(next.fissures[0].identity,'new');
});
test('expired world state does not acquire an invented countdown',async()=>{
  const {isFreshCycle,mergeWorldSnapshots,worldStatus}=await view;
  const x=mergeWorldSnapshots(old,{cycles:[],fissures:[]},2500);
  assert.deepEqual(x.fissures,[]);
  assert.equal(isFreshCycle(x.cycles[0],2500),false);
  assert.match(worldStatus(x,2500),/Нет свежих данных/);
});
test('partial status names all unavailable planets',async()=>{
  const {worldStatus}=await view;
  const result=worldStatus(old,1000);
  assert.match(result,/Долина Сфер/);
  assert.match(result,/Камбионский дрейф/);
  assert.doesNotMatch(result,/Земля/);
});
test('events table renders explicit fissure schema and verified time',()=>{
  assert.match(component,/e\.tier\|\|e\.name/);
  assert.match(component,/e\.mission\|\|e\.state/);
  assert.match(component,/e\.node\|\|'—'/);
  assert.match(component,/cycleRemaining\(e\.expiry\)/);
});
test('world refresh covers both event pages and background Baro reminders in Electron',()=>{
  assert.match(component,/const worldTicker\s*=\s*setInterval\(\(\)=>\{\s*if\(\(route==='overview'\s*\|\|\s*current\.world\s*\|\|\s*state\.baro_reminders\)\s*&&\s*isDesktop\(\)\)\s*fetchWorld\(true\);\s*\},60_000\);/);
  assert.match(component,/if\(x\.event==='calendar_settings'\)state=\{\.\.\.state,baro_reminders:x\.value\};/);
});


test('Requiem/Omnia remain at top regardless of timer and stable within tier',async()=>{
  const {sortFissures}=await view;
  const input=[
    {identity:'l',tier:'Лит',expiry:1001},
    {identity:'om2',tier:'Омния',expiry:1700},
    {identity:'r2',tier:'Реквием',expiry:1900},
    {identity:'om1',tier:'Омния',expiry:1500},
    {identity:'r1',tier:'Реквием',expiry:1800},
    {identity:'a',tier:'Акси',expiry:1000},
    {identity:'n',tier:'Нео',expiry:1200},
    {identity:'m',tier:'Мезо',expiry:1300}
  ];
  const snapshot=JSON.stringify(input);
  assert.deepEqual(sortFissures(input).map(x=>x.identity),
    ['r1','r2','om1','om2','l','m','n','a']);
  assert.equal(JSON.stringify(input),snapshot,'Do not mutate live worldstate');
  assert.deepEqual(sortFissures(null),[]);
});

test('special fissures keep distinct marks for localized and English tiers', async()=>{
  const {fissureAccent}=await view;
  for (const tier of ['Омния','Omnia']) assert.equal(fissureAccent({tier}),'omnia');
  for (const name of ['Реквием','Requiem']) assert.equal(fissureAccent({name}),'requiem');
  for (const tier of ['Лит','Neo',null]) assert.equal(fissureAccent({tier}),'');
});

test('mode says Steel Path only when API explicitly supplies true',async()=>{
  const {fissureMode}=await view;
  assert.equal(fissureMode(true),'Стальной путь');
  assert.equal(fissureMode(false),'Обычная');
  for(const other of [undefined,null,0,1,'true','false']) {
    assert.equal(fissureMode(other),'Неизвестно');
  }
});

test('fissure layout uses compact second line, not an extra table column',()=>{
  const css=fs.readFileSync(path.join(__dirname,'../src/theme.css'),'utf8');
  assert.match(component,/freshFissures=\$derived\(sortFissures\(/);
  assert.match(component,/class="fissure-tier-cell"/);
  assert.match(component,/class="fissure-mode"/);
  assert.match(component,/fissureMode\(e\.is_hard\)/);
  assert.match(css,/\.fissures \.fissure-mode/);
  assert.match(component,/<th>УРОВЕНЬ<\/th><th>МИССИЯ<\/th><th>МЕСТО<\/th><th>ДО КОНЦА<\/th>/);
});

test('a resumed renderer and a fresh IPC response synchronize the countdown clock',()=>{
  const receive=component.slice(component.indexOf('async function fetchWorld'),component.indexOf('async function copyReply'));
  assert.match(receive,/clockNow=Math[.]floor\(Date[.]now\(\)\/1000\);\s*world=mergeWorldSnapshots/);
  assert.match(component,/addEventListener\('visibilitychange',resumeClocks\)/);
  assert.match(component,/removeEventListener\('visibilitychange',resumeClocks\)/);
});
