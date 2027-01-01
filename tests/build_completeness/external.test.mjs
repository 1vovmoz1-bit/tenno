import test from 'node:test';
import assert from 'node:assert/strict';
import {deflateRawSync} from 'node:zlib';
import {readFileSync} from 'node:fs';
import {readExternal,bookmark} from '../../electron_ui/src/features/build-completeness/external.mjs';
import {exportBuild,readDraft} from '../../electron_ui/src/features/build-completeness/model.mjs';
import {loadout} from '../../electron_ui/src/features/build-completeness/equipment.mjs';
import {combine,healthDamage} from '../../electron_ui/src/features/build-completeness/combat-effects.mjs';
import {equipmentStats} from '../../electron_ui/src/features/build-completeness/statistics.mjs';
import native from '../../electron_ui/native/arsenyx.cjs';

const item={kind:'equipment',category:'Warframes',id:'/Lotus/Powersuits/Ninja/Ninja',name_en:'Ash',sockets:['aura','exilus'],max_capacity:60};
const mod={kind:'mod',id:'/Lotus/Upgrades/Mods/Warframe/AvatarHealthMaxMod',name_en:'Vitality',socket:'normal'};
const catalog=new Map([[item.id,item],[mod.id,mod]]);
const body={v:1,f:item.id.slice(7),r:1,s:[[0,0,'m'],[0,0,'n'],[mod.id.slice(7),10,'v']],a:[['Duration',1]],h:['Ability',0]};
test('Alan.Games j/z links, exact slot order and JSON v3 round trip',async()=>{
  for(const kind of ['j','z']){
    const json=Buffer.from(JSON.stringify(body));
    const url='https://alan.games/builder/#b='+kind+(kind==='z'?deflateRawSync(json):json).toString('base64url');
    const result=await readExternal(url,catalog);
    assert.deepEqual(result.equipment[0].slots[0],{id:mod.id,rank:10,polarity:'vazarin'});
    assert.equal(result.equipment[0].slots[8].polarity,'madurai');
    assert.equal(result.equipment[0].slots[9].polarity,'naramon');
    assert.equal(result.equipment[0].capacity,60);
    assert.equal(result.source.notes.length,2);
    assert.deepEqual(readDraft(exportBuild(result),catalog),result);
    assert.equal(loadout(result).source,undefined);
  }
  await assert.rejects(readExternal('https://alan.games/builder/#b=z'+deflateRawSync(Buffer.alloc(300000)).toString('base64url'),catalog));
});
test('Overframe clipboard only, explicit rank and unknown polarity',async()=>{
  const text='https://overframe.gg/build/12/ash/test/\nforma | 3\nVitality Rank 10\nArcane Energize';
  const b=await readExternal(text,catalog);
  assert.equal(b.equipment[0].setup.forma,3);
  assert.equal(b.equipment[0].slots[0].polarity,null);
  assert.equal(b.equipment[0].slots[0].rank,10);
  assert.deepEqual(b.source.notes,['Arcane Energize']);
  assert.doesNotMatch(bookmark,/fetch|cookie|localStorage|eval\(/);
  await assert.rejects(readExternal('https://overframe.gg/build/12/ash/\n12\nVitality',catalog));
});
test('Arsenyx public API only, bounded response, no redirects, special sockets, separate shard terms',async()=>{
  const data={slug:'a1',visibility:'PUBLIC',name:'Test',item:{uniqueName:item.id},formaCount:3,
    buildData:{version:1,hasReactor:true,slots:{'normal-0':{mod:{uniqueName:mod.id},rank:8}},
      formaPolarities:{'aura-0':'any','normal-0':'vazarin'},shards:[{color:'crimson',stat:'Ability Strength',tauforged:true}],
      arcanes:[{arcane:{name:'A',uniqueName:'/Lotus/A'},rank:5}],incarnonPerks:['a'],helminth:{1:{name:'X'}}}};
  const request=async(url,args)=>{
    assert.equal(url,'https://api.arsenyx.com/builds/a1');
    assert.equal(args.redirect,'error');assert.equal(args.credentials,'omit');
    return new Response(JSON.stringify(data));
  };
  const b=await readExternal('https://www.arsenyx.com/builds/a1',catalog,id=>native.publicBuild(id,request));
  assert.equal(b.equipment[0].slots[8].polarity,'universal');
  assert.equal(b.equipment[0].slots[0].rank,8);
  assert.equal(b.equipment[0].setup.rank,null);
  assert.deepEqual(readDraft(exportBuild(b),catalog),b);
  assert.equal(equipmentStats(b.equipment[0],catalog,{},()=>false,0,{shards:b.source.shards}).rows.find(r=>r.key==='strength').after,115);
  await assert.rejects(native.publicBuild('../admin',request));
  await assert.rejects(native.publicBuild('a1',async()=>new Response('x'.repeat(530000))));
  await assert.rejects(readExternal('https://arsenyx.com.evil.example/builds/a1',catalog));
});
test('HCET and slot priority, capped enemy armor, Hek direct impact and expected procs',()=>{
  const values={cold:10,toxin:20,heat:30,electricity:40,viral:7};
  assert.deepEqual(combine(values,[]),{blast:40,corrosive:60,viral:7});
  assert.deepEqual(combine(values,[{i:2,key:'toxin',value:10},{i:0,key:'cold',value:10}]),{viral:37,radiation:70});
  assert.equal(healthDamage({impact:100},{armor:675,type:'impact',modifier:50}),82.5);
  assert.equal(healthDamage({impact:100},{armor:2701,type:'impact',modifier:0}),null);
  const facts=JSON.parse(readFileSync(new URL('../../electron_ui/src/features/build-completeness/stat-catalog.json',import.meta.url)));
  const id='/Lotus/Weapons/Tenno/Shotgun/QuadShotgun';
  const r=equipmentStats({id,slots:[]},new Map([[id,{category:'Primary'}]]),facts,()=>false,0,{target:{armor:2700,type:'impact',modifier:0}});
  assert.ok(Math.abs(r.rows.find(x=>x.key==='healthHit').after-7.5)<1e-8);
  assert.ok(Math.abs(r.rows.find(x=>x.key==='statusShot').after-.749)<1e-8);
});

test('Arsenyx ?v=1 uses its own slots, ranks, any vs blank universal, not the default variant',async()=>{
  const base={version:1,hasReactor:true,variants:[{slots:{}},
    {label:'B',slots:{'normal-3':{mod:{uniqueName:mod.id},rank:8}},
      formaPolarities:{'normal-3':'any','normal-1':'universal'}}]};
  const data={name:'Build',item:{uniqueName:item.id},buildData:base};
  const link='https://arsenyx.com/builds/a1?v=1';
  const b=await readExternal(link,catalog,async slug=>{assert.equal(slug,'a1');return data;});
  assert.equal(b.equipment[0].slots[3].id,mod.id);assert.equal(b.equipment[0].slots[3].rank,8);
  assert.equal(b.equipment[0].slots[3].polarity,'universal');assert.equal(b.equipment[0].slots[1].polarity,'none');
  assert.match(b.source.notes[0],/B/);assert.deepEqual(readDraft(exportBuild(b),catalog),b);
  await assert.rejects(readExternal(link.replace('v=1','v=8'),catalog,async()=>data),/вариант/);
  let reads=0;
  await assert.rejects(readExternal(link+'&other=1',catalog,async()=>{reads++;return data;}));
  assert.equal(reads,0);
});
