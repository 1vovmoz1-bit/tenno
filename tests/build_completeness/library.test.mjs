import test from 'node:test';
import assert from 'node:assert/strict';
import {newSlot,exportBuild,readDraft,importBuild,openLibrary,copyName,swapMods,evaluateDraft,reserveRows}
  from '../../electron_ui/src/features/build-completeness/model.mjs';
import {baseCapacity,emptySetup,formaPlan,loadout,unlockedRank}
  from '../../electron_ui/src/features/build-completeness/equipment.mjs';
import {modEffects} from '../../electron_ui/src/features/build-completeness/details.mjs';
import {fusion} from '../../electron_ui/src/features/build-completeness/engine.mjs';

const jade={id:'/Lotus/Jade',kind:'equipment',group:'Warframes',accepts:['warframe','aura'],
  tags:[],sockets:['aura','aura','exilus'],max_capacity:60,stacks:[{rank:null,quantity:1}]};
const mod={id:'/Lotus/Adaptation',kind:'mod',group:'Warframes',fits:'warframe',family:'adaptation',
  socket:'normal',requires:[],excludes:[],max_rank:10,polarity:'vazarin',base_drain:2,rarity:'rare',
  stacks:[{quantity:1,rank:9},{quantity:1,rank:4}]};
const aura={...mod,id:'/Lotus/Aura',socket:'aura',family:'aura',fits:'aura',base_drain:-2,max_rank:5,stacks:[]};
const second={...aura,id:'/Lotus/Second',family:'second'};
const utility={...mod,id:'/Lotus/Utility',family:'utility',socket:'utility'};
const items=[jade,mod,aura,second,utility], catalog=new Map(items.map(item=>[item.id,item]));
const slot=(item,rank,polarity='none',original='none')=>({id:item.id,rank,polarity,original});
const setup={rank:30,mastery:4,boosted:true,forma:2};
const draft=()=>({name:'Джейд',equipment:[{id:jade.id,setup:{...setup},capacity:60,
  slots:[slot(mod,7,'vazarin'),...Array.from({length:7},newSlot),slot(aura,5,'vazarin'),
    slot(second,3,'madurai'),slot(utility,2)]}]});
const memory=()=>({value:null,getItem(){return this.value;},setItem(_,v){this.value=v;}});

test('upgrade, copy, rename, delete and reopen preserve old records without guessing their dates',()=>{
  const storage=memory(), legacy=loadout(draft());
  storage.value=JSON.stringify([{id:'old',build:legacy}]);
  const store=openLibrary(storage);
  assert.equal(store.list()[0].updatedAt,undefined);
  assert.deepEqual(importBuild(exportBuild(legacy),catalog),legacy);
  const a=store.save('old',draft(),catalog);
  const copy={...draft(),name:copyName('Джейд',store.list())};
  const b=store.save('',copy,catalog);
  assert.notEqual(a,b);
  assert.notEqual(copyName('Джейд',store.list()),copy.name);
  store.rename(b,' Джейд • 2 ');
  assert.throws(()=>store.rename(b,' '));
  const rows=openLibrary(storage).list();
  assert.equal(rows[0].build.name,'Джейд • 2');
  assert.ok(rows.every(row=>Number.isSafeInteger(row.updatedAt)));
  assert.deepEqual(rows[1].build,draft());
  const stale=openLibrary(storage);
  store.remove(b);
  assert.throws(()=>stale.remove(a));
  assert.deepEqual(openLibrary(storage).list(),[rows[1]]);
});

test('v2 round trip includes both auras, Exilus, original and target polarities and capacity inputs',()=>{
  const build=draft(), raw=exportBuild(build);
  assert.equal(JSON.parse(raw).version,2);
  assert.deepEqual(importBuild(raw,catalog),build);
  const report=evaluateDraft(build,{items});
  assert.equal(report.invalid,'');
  assert.equal(report.equipment[0].bonus,18);
  assert.equal(report.equipment[0].drain,9);
  assert.equal(formaPlan(build.equipment[0]).total,3);
  assert.doesNotMatch(JSON.stringify(loadout(build)),/original|setup|forma/);
  for(const key of ['rank','mastery','boosted','forma']) {
    const bad=JSON.parse(raw);
    bad.build.equipment[0].setup[key]='false';
    assert.throws(()=>readDraft(JSON.stringify(bad),catalog));
  }
  build.equipment[0].capacity=35;
  assert.throws(()=>importBuild(exportBuild(build),catalog));
});

test('unknown, incompatible and over-ranked entries remain repairable without a plan or overwriting the original',()=>{
  const storage=memory(), store=openLibrary(storage);
  store.save('',draft(),catalog);
  const bad=draft(), gear=bad.equipment[0];
  gear.slots[0].id='/Lotus/Unreleased';
  gear.slots[1]=slot(aura,2);
  gear.slots[8].rank=6;
  const parsed=readDraft(exportBuild(bad),catalog);
  const report=evaluateDraft(parsed,{items});
  for(const i of [0,1,8])assert.ok(report.equipment[0].slots[i].invalidReason);
  assert.deepEqual(parsed,bad);
  assert.deepEqual(reserveRows(parsed,report,{}),[]);
  assert.throws(()=>store.save('',parsed,catalog));
  assert.deepEqual(store.list().map(row=>row.build),[draft()]);
  assert.throws(()=>readDraft('{"version":3}',catalog));
});

test('capacity depends on known inputs, unranked floor, mastery, booster and unlocked rank',()=>{
  const gear={setup:emptySetup(),slots:[]};
  assert.equal(baseCapacity(gear,jade),null);
  Object.assign(gear.setup,{rank:0,mastery:4,boosted:false});
  assert.equal(baseCapacity(gear,jade),17);
  gear.setup.boosted=true;
  assert.equal(baseCapacity(gear,jade),34);
  gear.setup.rank=25;
  assert.equal(baseCapacity(gear,jade),50);
  gear.setup.mastery=null;
  assert.equal(baseCapacity(gear,jade),null);
  gear.setup.rank=30;
  assert.equal(baseCapacity(gear,jade),60);
  assert.equal(baseCapacity(gear,{}),null);
  const weapon={max_capacity:80};
  Object.assign(gear.setup,{mastery:33,rank:34,forma:1});
  assert.equal(unlockedRank(gear,weapon),32);
  assert.equal(baseCapacity(gear,weapon),null);
  gear.slots=[slot(mod,7,'vazarin')];
  assert.equal(baseCapacity(gear,weapon),68);
  gear.slots[0].original=null;
  assert.equal(formaPlan(gear).total,null);
  assert.equal(baseCapacity(gear,weapon),null);
});

test('drag validates both destinations and keeps polarities attached to their cells',()=>{
  const gear=draft().equipment[0], before=structuredClone(gear);
  assert.equal(swapMods(gear,catalog,0,9),false);
  assert.equal(swapMods(gear,catalog,10,0),false);
  assert.deepEqual(gear,before);
  assert.equal(swapMods(gear,catalog,8,9),true);
  assert.deepEqual(gear.slots[8],slot(second,3,'vazarin'));
  assert.equal(swapMods(gear,catalog,10,1),true);
  assert.equal(gear.slots[1].id,utility.id);
  assert.equal(gear.slots[10].polarity,'none');
});

test('target and owned rank, drain, completion and fusion update together, independent of signed-in stock',()=>{
  const build=draft(), gear=build.equipment[0];
  const row=()=>evaluateDraft(build,{items}).equipment[0].slots[0];
  assert.deepEqual([row().ownedRank,row().drain,row().status,row().endo],[4,5,'upgrade',3360]);
  gear.slots[0].rank=9;
  assert.deepEqual([row().ownedRank,row().drain,row().status,row().endo],[9,6,'ready',0]);
  gear.capacity=null;
  assert.equal(row().drain,6);
  assert.deepEqual(fusion({...mod,stacks:null},0,7),{endo:3810,credits:184023});
  const localized={stats_ru:[['+1% урона'],[],['+3% урона','Длительность 3 с']],stats_en:[[],['+2% Damage']]};
  assert.deepEqual(modEffects(localized,2),['+3% урона','Длительность 3 с']);
  assert.deepEqual(modEffects(localized,1),['+2% Damage']);
  assert.deepEqual(modEffects(localized,3),[]);
});

test('two pieces of gear allocate distinct copies of the same mod after JSON import',()=>{
  const frame={...jade,id:'/Lotus/Frame',sockets:['aura','exilus']};
  const snapshot={items:[...items,frame]};
  const build=draft();
  build.equipment[0].slots[0].rank=9;
  build.equipment.push({id:frame.id,capacity:60,setup:{...setup},slots:[slot(mod,7)]});
  const restored=importBuild(exportBuild(build),new Map([...catalog,[frame.id,frame]]));
  const result=evaluateDraft(restored,snapshot);
  assert.equal(result.invalid,'');
  assert.deepEqual(result.equipment.map(g=>[g.slots[0].ownedRank,g.slots[0].status]),[[9,'ready'],[4,'upgrade']]);
});
