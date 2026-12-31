import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {equipmentStats} from '../../electron_ui/src/features/build-completeness/statistics.mjs';
import {compatible} from '../../electron_ui/src/features/build-completeness/model.mjs';
const facts=JSON.parse(readFileSync(new URL('../../electron_ui/src/features/build-completeness/stat-catalog.json',import.meta.url)));
const base='/Lotus/Upgrades/Mods/', frame='/Lotus/Powersuits/Excalibur/Excalibur',hek='/Lotus/Weapons/Tenno/Shotgun/QuadShotgun';
const vitality='Warframe/AvatarHealthMaxMod', intensify='Warframe/AvatarAbilityStrengthMod', overextended='Warframe/DualStat/CorruptedRangePowerWarframe';
function setup(id,group,slots,rank=30) {
  const cat=new Map(),wf=group==='Warframes',fit=wf?'warframe':'shotgun';
  const item={kind:'equipment',id,category:group,group,accepts:[fit],sockets:wf?['aura','exilus']:['exilus'],tags:[]};
  cat.set(id,item);
  const gear={id,setup:{rank},slots:slots.map(([name,r,max,other={}])=>{
    const ref=base+name;
    cat.set(ref,{kind:'mod',id:ref,name_en:name,family:name,group,fits:fit,socket:'normal',polarity:'madurai',requires:[],excludes:[],max_rank:max,base_drain:2,...other});
    return {id:ref,rank:r,polarity:null};
  })};
  return equipmentStats(gear,cat,facts,compatible);
}
const stat=(s,k)=>s.rows.find(r=>r.key===k);
test('DE rank 30 and real WFCD rank lines: Vitality 370 → 740; two sources of ability strength',()=>{
  const s=setup(frame,'Warframes',[[vitality,10,10],[intensify,5,5],[overextended,5,5]]);
  assert.deepEqual([stat(s,'health').base,stat(s,'health').after],[370,740]);
  assert.equal(stat(s,'strength').after,70);assert.equal(stat(s,'strength').terms.length,2);
  assert.equal(stat(s,'radius').after,190);assert.equal(s.known,3);
  assert.equal(stat(setup(frame,'Warframes',[[vitality,0,10]],0),'health').after,294.3);
});
test('unknown/intermediate ranks do not interpolate; separate Wisp and Wisp Prime; Hildryn legitimately has zero energy',()=>{
  assert.equal(stat(setup(frame,'Warframes',[],12),'health').after,null);
  assert.equal(stat(setup(frame,'Warframes',[],12),'armor').after,240);
  assert.equal(stat(setup('/Lotus/Powersuits/Wisp/Wisp','Warframes',[]),'shields').base,280);
  assert.equal(stat(setup('/Lotus/Powersuits/Wisp/WispPrime','Warframes',[]),'shields').base,370);
  assert.equal(stat(setup('/Lotus/Powersuits/IronFrame/IronFrame','Warframes',[]),'energy').base,0);
});
test('real Hek separations: damage per pellet; multishot; inverse reload time, no stack or DPS',()=>{
  const s=setup(hek,'Primary',[
    ['Shotgun/WeaponDamageAmountMod',5,5],['Shotgun/DualStat/ColdDmgReloadSpeedMod',3,3],
    ['Shotgun/WeaponFireIterationsSPMod',10,10,{stats_ru:{10:['+110% мультивыстрела','При убийстве: ещё один эффект.']}}]
  ]);
  assert.equal(stat(s,'dmg').base,75);assert.equal(stat(s,'dmg').after,228);
  assert.ok(Math.abs(stat(s,'multi').after-14.7)<1e-8);assert.equal(stat(s,'reload').after,2/1.4);
  assert.equal(s.mods[2].partial,true);assert.match(s.mods[2].state,/Условный/);
  assert.equal(s.mods[2].text.length,2);assert.ok(!s.rows.some(x=>/DPS/i.test(x.key)));
});
test('invalid duplicates, ranks, unknown effects and mismatched sockets never enter totals',()=>{
  const s=setup(frame,'Warframes',[[vitality,10,10],[vitality,10,10],[intensify,8,5],
    ['Unimplemented',0,5,{stats_ru:[['После переката: ускорение']]}],[overextended,5,5,{fits:'other'}]]);
  assert.equal(s.known,0);assert.equal(stat(s,'health').after,370);assert.equal(stat(s,'strength').after,100);
  assert.equal(s.mods[3].state,'Условный эффект');assert.equal(s.mods[4].state,'Конфликт слота');
});
test('absent equipment stats do not become zero and a new rank ceiling invalidates older numbers',()=>{
  const s=setup('/Lotus/Unknown/NewRifle','Primary',[['Shotgun/WeaponDamageAmountMod',5,6]]);
  assert.equal(s.missing,true);assert.equal(s.known,0);assert.ok(!s.rows.some(r=>r.base===0));
});

test('WFCD attack modes are distinct: Acceltra impact with Serration; explosion is explicitly reference-only',()=>{
  const id='/Lotus/Weapons/Tenno/LongGuns/SapientPrimary/SapientPrimaryWeapon', mod=base+'Rifle/WeaponDamageAmountMod';
  const item={id,kind:'equipment',category:'Primary',group:'Primary',accepts:['rifle'],sockets:['exilus'],tags:[]};
  const catalog=new Map([[id,item],[mod,{id:mod,kind:'mod',name_en:'Serration',group:'Primary',fits:'rifle',family:'serration',
    requires:[],excludes:[],max_rank:10,base_drain:4,polarity:'madurai',socket:'normal'}]]);
  const gear={id,slots:[{id:mod,rank:10}]};
  const hit=equipmentStats(gear,catalog,facts,compatible), blast=equipmentStats(gear,catalog,facts,compatible,1);
  assert.deepEqual(hit.attacks,['Попадание ракеты','Взрыв ракеты']);
  assert.deepEqual([stat(hit,'dmg').base,stat(hit,'dmg').after],[35,92.75]);
  assert.deepEqual([stat(blast,'dmg').base,stat(blast,'dmg').after,blast.known,blast.referenceOnly],[44,null,0,true]);
  assert.equal(stat(blast,'multi'),undefined);
  assert.equal(stat(blast,'puncture').base,35.2);
});
test('Lenz, Mutalist Cernos and Corinth never mix charge tiers, clouds, explosions or mode-specific crit',()=>{
  const inspect=(id,i)=>{
    const catalog=new Map([[id,{category:'Primary'}]]);
    return equipmentStats({id,slots:[]},catalog,facts,()=>false,i);
  };
  const bow='/Lotus/Weapons/Corpus/Bow/Longbow/CrpBow', inf='/Lotus/Weapons/Infested/Bow/InfCernosBow/InfCernos';
  assert.deepEqual([0,1,2].map(i=>stat(inspect(bow,i),'dmg').base),[50,10,660]);
  assert.deepEqual([0,1,2].map(i=>stat(inspect(inf,i),'dmg').base),[205,410,5]);
  assert.equal(stat(inspect('/Lotus/Weapons/Tenno/LongGuns/TnHeavyShotgun/TnHeavyShotgunGun',1),'crit').base,4);
  const sparse={equipment:{'/lotus/test':{multi:3,attacks:[{name:'Normal Attack',crit:12},{name:'Radial Attack',dmg:5,parts:{heat:5}}]}},mods:{}};
  const noLeak=equipmentStats({id:'/Lotus/Test',slots:[]},new Map(),sparse,()=>false,1);
  assert.equal(stat(noLeak,'crit'),undefined);assert.equal(stat(noLeak,'multi'),undefined);
});
