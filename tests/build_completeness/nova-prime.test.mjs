import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {loadoutStats} from '../../electron_ui/src/features/build-completeness/statistics.mjs';
import {compatible} from '../../electron_ui/src/features/build-completeness/model.mjs';
const facts=JSON.parse(readFileSync(new URL('../../electron_ui/src/features/build-completeness/stat-catalog.json',import.meta.url)));
const base='/Lotus/Powersuits/AntiMatter/Anti',prime='/Lotus/Powersuits/AntiMatter/NovaPrime';
const dir='/Lotus/Upgrades/Mods/Warframe/';
const dur=dir+'Expert/AvatarAbilityDurationModExpert',str=dir+'Expert/AvatarAbilityStrengthModExpert',
  narrow=dir+'DualStat/CorruptedDurationRangeWarframe',range=dir+'AvatarAbilityRangeMod';
const keys=['primeWaveRadius','primeSlow','primeSpeed'];
function setup(id=base){
  const gear={id,setup:{rank:30},slots:[]},wp={id:'/Lotus/Weapons/Tenno/LongGuns/PrimeFulmin/PrimeFulmin',slots:[]};
  const item=(id,group,fit)=>({id,kind:'equipment',category:group,group,accepts:[fit],sockets:['exilus'],tags:[]});
  const cat=new Map([[id,item(id,'Warframes','warframe')],[wp.id,item(wp.id,'Primary','rifle')]]);
  for(const [mid,max_rank] of [[dur,10],[str,10],[narrow,10],[range,5]]){
    cat.set(mid,{id:mid,kind:'mod',group:'Warframes',fits:'warframe',family:mid,socket:'normal',
      max_rank,base_drain:4,polarity:'madurai',requires:[],excludes:[]});
  }
  const input={gear,id,slot:'native'};
  const calc=(choice=input,table=facts)=>loadoutStats([gear,wp],cat,table,compatible,{},{primeChoice:choice}).reports;
  const rows=(r)=>keys.map(k=>r.rows.find(x=>x.key===k));
  return {gear,input,calc,rows,values:()=>rows(calc()[0]).map(r=>r.after)};
}
test('Nova / Nova Prime: baseline and real ranked duration mods yield 35 / 50 / 65 m',()=>{
  for(const id of [base,prime]){
    const {gear,calc,rows,values}=setup(id);
    assert.deepEqual(values(),[35,50,50]);
    gear.slots=[{id:dur,rank:9}];assert.deepEqual(values(),[50,50,50]);
    gear.slots=[{id:dur,rank:10},{id:narrow,rank:4}];assert.deepEqual(values(),[65,50,50]);
    const [frame,weapon]=calc();
    assert.deepEqual(rows(frame)[0].terms.map(t=>[t.key,t.rank]),[['duration',10],['duration',4]]);
    assert.ok(rows(weapon).every(r=>!r));assert.ok(!frame.rows.some(r=>/dps/i.test(r.key)));
  }
});
test('Range alone does not extend the prime wave; Range and wave are different groups',()=>{
  const {gear,calc,rows,values}=setup();gear.slots=[{id:range,rank:5}];
  const r=calc()[0],rangeRow=r.rows.find(x=>x.key==='radius');
  assert.equal(rangeRow.after,145);assert.notEqual(rows(r)[0].group,rangeRow.group);
  assert.deepEqual(values(),[35,50,50]);assert.deepEqual(rows(r)[0].terms,[]);
});
test('tap slow and hold speed use identical strength magnitude and cap at 75%',()=>{
  const {gear,values}=setup();for(const [rank,want] of [[8,72.5],[9,75],[10,75]]){
    gear.slots=[{id:str,rank}];assert.deepEqual(values(),[35,want,want]);
  }
});
test('unknown frame/mod rank, unresolved modes, missing ability ID and other gear never yield trusted finals',()=>{
  const {gear,input,calc,rows}=setup();
  const finals=(r)=>rows(r).map(x=>x?.after??null);
  const none=[null,null,null];
  for(const choice of [null,{...input,slot:'replaced'},{...input,gear:{...gear}},{...input,id:prime}]){
    assert.deepEqual(finals(calc(choice)[0]),none);
  }
  for(const rank of [null,29,31]){gear.setup.rank=rank;assert.deepEqual(finals(calc()[0]),none);}
  gear.setup.rank=30;
  const f={...facts,equipment:{...facts.equipment,[base.toLowerCase()]:{...facts.equipment[base.toLowerCase()],abilities:[]}}};
  assert.deepEqual(finals(calc(input,f)[0]),none);
  for(const slot of [{id:dur,rank:99},{id:'/missing',rank:0}]){
    gear.slots=[slot];const [r]=calc();assert.deepEqual(finals(r),none);
    assert.deepEqual(rows(r).map(x=>x.base),[35,50,50]);
    assert.match(r.prime.reason,/мод/i);
  }
});
