'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const view=import('../src/worldstate-view.mjs');
const component=fs.readFileSync(path.join(__dirname,'../src/App.svelte'),'utf8');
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
  assert.match(component,/page==='Реликвии и события'\) && isDesktop\(\)\)fetchWorld/);
});
