import test from 'node:test';
import assert from 'node:assert/strict';
import {openLibrary,importBuild,exportBuild} from '../../electron_ui/src/features/build-completeness/model.mjs';
import {evaluate} from '../../electron_ui/src/features/build-completeness/engine.mjs';
import ipc from '../../electron_ui/native/api-commands.cjs';

const frame={kind:'equipment',id:'/Lotus/Powersuits/Excalibur/Excalibur',category:'Warframes',
  type:'Warframe',sockets:['aura','exilus'],max_capacity:60,accepts:['warframe','aura','excalibur']};
const vitality={id:'/Lotus/Upgrades/Mods/Warframe/AvatarHealthMaxMod',kind:'mod',type:'Warframe Mod',
  fits:'warframe',family:'vitality',socket:'normal',polarity:'vazarin',max_rank:10,base_drain:2};
const umbral={...vitality,id:'/Lotus/Upgrades/Mods/Sets/Umbra/WarframeUmbraModA',polarity:'umbra',base_drain:6};
const rifle={...vitality,id:'/Lotus/Upgrades/Mods/Rifle/WeaponDamageAmountMod',family:'serration',type:'Primary Mod',fits:'rifle'};
const aura={...vitality,id:'/Lotus/Upgrades/Mods/Aura/PlayerMeleeAuraMod',family:'steel charge',
  socket:'aura',fits:'aura',polarity:'madurai',max_rank:5,base_drain:-4};
const items=[frame,vitality,umbral,rifle,aura],catalog=new Map(items.map(item=>[item.id,item]));
const slot=(item,rank=0,polarity='none')=>({id:item?.id??'',rank,polarity});
const build=(slots,capacity=30,id=frame.id)=>({name:'Фрейм',equipment:[{id,slots,capacity}]});
test('reject invalid equipment, mismatched and conflicting mods, rank, capacity and special slots before import or write',()=>{
  let written=null;
  const store=openLibrary({getItem:()=>written,setItem:(_,s)=>written=s});
  for (const bad of [build([],30,vitality.id),build([slot(rifle)]),build([slot(vitality),slot(umbral)]),
    build([slot(vitality),slot(vitality)]),build([slot(vitality,11)]),build([slot(vitality,1,null)]),
    build([slot(vitality,10)],11),build([slot(vitality)],null),build([],61),build([slot(aura)]),
    build([...Array(9).fill(slot()),slot(vitality)]),build(Array(11).fill(slot()))]){
    assert.throws(()=>store.save('',bad,catalog));
    assert.throws(()=>importBuild(JSON.stringify({version:1,build:bad}),catalog));
    assert.equal(written,null);
  }
  assert.throws(()=>store.save('',build([])));
  const ok=build([slot(vitality,10,'vazarin')],6);
  assert.deepEqual(importBuild(exportBuild(ok),catalog),ok);
  store.save('',ok,catalog);
  assert.ok(written);
});
test('aura bonus and regular drain use distinct rounding, validated by the IPC engine',()=>{
  const ok=build([slot(vitality,10),...Array(7).fill(slot()),slot(aura,5,'madurai')],4);
  assert.deepEqual(importBuild(exportBuild(ok),catalog),ok);
  const result=evaluate(ok,{items}).equipment[0];
  assert.equal(result.drain,12);
  assert.equal(result.bonus,18);
  assert.ok(ipc.API.has('build_validate'));
});
