import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {performance} from 'node:perf_hooks';
import {loadoutStats,equipmentStats} from '../../electron_ui/src/features/build-completeness/statistics.mjs';
import {compatible} from '../../electron_ui/src/features/build-completeness/model.mjs';
import {perImpact,chanceTier} from '../../electron_ui/src/features/build-completeness/combat-effects.mjs';
const facts=JSON.parse(readFileSync(new URL('../../electron_ui/src/features/build-completeness/stat-catalog.json',import.meta.url)));
const w='/Lotus/Powersuits/Wisp/WispPrime',gun='/Lotus/Weapons/Tenno/LongGuns/PrimeFulmin/PrimeFulmin';
const b='/Lotus/Upgrades/Mods/Rifle/WeaponBleedOnImpactProcRifleMod',str='/Lotus/Upgrades/Mods/Warframe/AvatarAbilityStrengthMod';
const get=(r,k)=>r.rows.find(x=>x.key===k);
const near=(x,y)=>assert.ok(Number.isFinite(x)&&Math.abs(x-y)<1e-8,`${x} != ${y}`);
function fixture(){
  const item=(id,group,fit)=>({id,kind:'equipment',category:group,group,accepts:[fit],sockets:['exilus'],tags:[]});
  const mod=(id,group,fit)=>({id,kind:'mod',name_en:id===b?'Internal Bleeding':'Intensify',max_rank:5,group,fits:fit,
    family:id,base_drain:4,polarity:'madurai',socket:'normal',requires:[],excludes:[]});
  const cat=new Map([[w,item(w,'Warframes','warframe')],[gun,item(gun,'Primary','rifle')],[b,mod(b,'Primary','rifle')],[str,mod(str,'Warframes','warframe')]]);
  const frame={id:w,setup:{rank:30},slots:[]},weapon={id:gun,slots:[{id:b,rank:5}]};
  const calc=(scenario={},index=1,table=facts)=>loadoutStats([weapon,frame],cat,table,compatible,{[gun]:index},scenario);
  return {cat,frame,weapon,calc};
}
test('real Fulmin semi fixture, opt-in Wisp rank-3 Reservoirs, per-Impact chance not chance per bullet',()=>{
  const {calc,frame,weapon}=fixture();
  const off=calc(),on=calc({haste:true,closeRange:true}),a=off.reports[0],z=on.reports[0];
  assert.equal(off.scenario.hasteActive,false);assert.equal(on.scenario.hasteActive,true);
  near(get(a,'speed').after,2.17);near(get(z,'speed').after,2.821);
  assert.deepEqual([get(a,'bleedOnImpact').after,get(z,'bleedOnImpact').after],[70,35]);
  assert.match(get(z,'bleedOnImpact').note,/70%.*35%/);
  assert.deepEqual([get(a,'forcedImpact').after,get(z,'forcedImpact').after],[null,100]);
  assert.equal(get(z,'speed').terms[0].gearId,w);assert.match(get(z,'speed').terms[0].sourceId,/reservoirability$/);
  assert.equal(z.mods[0].terms[0].sourceId,b);assert.equal(on.coverage.full,1);
  assert.deepEqual([get(z,'status').after,get(z,'statusMin').after,get(z,'statusNext').after],[22,0,22]);
  assert.ok(!get(z,'mag'));assert.ok(!get(z,'reload'));
  assert.deepEqual(['batteryCapacity','rechargeDelay','rechargeRate'].map(k=>get(z,k).after),[80,.7,40]);
  assert.ok(!z.rows.some(r=>/dps/i.test(r.key)));
  frame.slots.push({id:str,rank:5});
  near(get(calc({haste:true}).reports[0],'speed').after,2.17*1.39);
  weapon.slots[0].rank=0;
  assert.equal(get(calc().reports[0],'bleedOnImpact').after,20);
  assert.equal(get(calc({haste:true}).reports[0],'bleedOnImpact').after,10);
});
test('mode, missing source and ambiguous frame, rank, duplicate or illegal mod clear the relevant effect',()=>{
  const {cat,calc,frame,weapon}=fixture();
  const auto=calc({haste:true,closeRange:true},0);
  assert.equal(auto.reports[0].modeId,'fulmin:auto');assert.equal(auto.scenario.closeRangeActive,false);
  assert.equal(get(auto.reports[0],'forcedImpact'),undefined);assert.equal(get(auto.reports[0],'projectileSpeed'),undefined);
  near(get(auto.reports[0],'speed').after,9.33*1.3);
  assert.equal(get(auto.reports[0],'bleedOnImpact').after,35);
  const two=loadoutStats([frame,frame,weapon],cat,facts,compatible,{[gun]:1},{haste:true});
  assert.equal(two.scenario.hasteActive,false);assert.match(two.scenario.reason,/несколько/);
  frame.setup.rank=null;assert.equal(calc({haste:true}).scenario.hasteAvailable,false);
  frame.setup.rank=30;frame.slots.push({id:'/missing',rank:5});
  assert.equal(calc({haste:true}).scenario.hasteAvailable,false);
  frame.slots=[];weapon.slots.push({id:'/missingFireRate',rank:0});
  assert.equal(get(calc().reports[0],'bleedOnImpact').after,null);
  weapon.slots.pop();weapon.slots.push({id:b,rank:5});
  assert.equal(get(calc().reports[0],'bleedOnImpact'),undefined);assert.equal(calc().coverage.unmodeled,2);
  weapon.slots.pop();weapon.slots[0].rank=6;
  assert.equal(get(calc().reports[0],'bleedOnImpact'),undefined);
  weapon.slots[0].rank=5;cat.get(b).fits='pistol';
  assert.equal(get(calc().reports[0],'bleedOnImpact'),undefined);
});
test('threshold uses full precision; absent speed and missing mode ID never guess a proc or an external link',()=>{
  assert.deepEqual([2.499,2.5,2.501,null,0].map(v=>perImpact(35,v)),[70,35,35,null,null]);
  const {calc}=fixture(),f={...facts,equipment:{...facts.equipment}};
  const profile=structuredClone(f.equipment[gun.toLowerCase()]);f.equipment[gun.toLowerCase()]=profile;
  delete profile.attacks[1].speed;
  const r=calc({haste:true,closeRange:true},1,f);
  assert.equal(r.scenario.hasteAvailable,false);assert.equal(get(r.reports[0],'bleedOnImpact').after,null);
  assert.match(get(r.reports[0],'bleedOnImpact').note,/не подтверждена/);
  profile.attacks[1].speed=2.17;delete profile.attacks[1].modeId;
  assert.equal(calc({haste:true},1,f).scenario.hasteActive,false);
  assert.equal(get(calc({closeRange:true},1,f).reports[0],'forcedImpact'),undefined);
});
test('ordinary tier boundaries, target-free body hit, and fallback/reference-only distinctions',()=>{
  assert.deepEqual([0,99,100,150,200,300,325].map(chanceTier),[
    {min:0,next:0},{min:0,next:99},{min:1,next:0},{min:1,next:50},{min:2,next:0},{min:3,next:0},{min:3,next:25}
  ]);assert.equal(chanceTier(null),null);
  const {calc}=fixture(),r=calc().reports[0];
  near(get(r,'meanHit').after,550*(1+.3*1.2));
  assert.deepEqual([get(r,'fallStart').base,get(r,'fallEnd').base,get(r,'fallLoss').base],[12,24,66.66]);
  assert.equal(get(r,'projectileSpeed').after,null);
  const mg=Object.entries(facts.equipment).find(([,e])=>e.windup>0&&e.attacks?.some(a=>a.ordinaryInstance));
  assert.ok(mg);
  const cat=new Map([[mg[0],{category:'Melee'}]]);
  const melee=i=>equipmentStats({id:mg[0],slots:[]},cat,facts,compatible,i);
  const normal=melee(mg[1].attacks.findIndex(a=>a.ordinaryInstance));
  assert.ok(Number.isFinite(get(normal,'meanHit').after));assert.ok(!get(normal,'shot'));
  const slam=melee(mg[1].attacks.findIndex(a=>a.name==='Slam Attack'));
  assert.ok(!get(slam,'meanHit'));assert.ok(!get(slam,'statusNext'));
});
test('bounded in-memory loadout (16 pieces): no runtime data calls, timing is advisory',t=>{
  const {cat,frame,weapon}=fixture(),gears=[frame,...Array.from({length:15},()=>weapon)];
  let result;const n=120,start=performance.now();
  for(let i=0;i<n;i++)result=loadoutStats(gears,cat,facts,compatible,{[gun]:1},{haste:i%2===1,closeRange:true});
  assert.equal(result.reports.length,16);assert.equal(result.coverage.full,15);
  t.diagnostic(`Node: 16 pieces × ${n} projections; ${((performance.now()-start)/n).toFixed(2)} ms / edit, synthetic loadout`);
});
