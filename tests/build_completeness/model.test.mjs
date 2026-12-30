import test from 'node:test';
import assert from 'node:assert/strict';
import {addBuildGoals, farmTargets, exportBuild, importBuild, openLibrary, loadSnapshot,
        reserveRows, resolveBuildIds, indexIds, resolveTargets, resolveId} from '../../electron_ui/src/features/build-completeness/model.mjs';
import {evaluate} from '../../electron_ui/src/features/build-completeness/engine.mjs';
import {planFarm} from '../../electron_ui/src/features/farm-routes/planner.mjs';
import {searchCollection} from '../../electron_ui/src/features/collection-crafting/labels.mjs';
import ipc from '../../electron_ui/native/api-commands.cjs';

const frame={id:'/Lotus/Frame',kind:'equipment',group:'Warframes',tags:[],accepts:['warframe'],sockets:['aura','exilus'],max_capacity:60,stacks:[{rank:null,quantity:1}]};
const mod={id:'/Lotus/Boost',kind:'mod',group:'Warframes',requires:[],excludes:[],fits:'warframe',family:'boost',socket:'normal',polarity:'madurai',base_drain:6,name_ru:'Усиление',name_en:'Intensify',max_rank:5,
  aliases:['Сила'],stacks:[{rank:0,quantity:1}],sources:[]};
const items=[frame,mod], catalog=new Map(items.map(item=>[item.id,item]));
const slot={id:mod.id,rank:3,polarity:'none'};
const build={name:'Стальной путь',equipment:[{id:frame.id,capacity:30,slots:[slot]}]};
const memory=()=>({value:null,getItem(){return this.value;},setItem(_,value){this.value=value;}});

test('multiple builds survive editing and reopening, without prices or stock',()=>{
  const storage=memory(), store=openLibrary(storage);
  const a=store.save('',build,catalog), b=store.save('',{...build,name:'Второй'},catalog);
  store.save(a,{...build,name:'Первый'},catalog);
  assert.deepEqual(openLibrary(storage).list().map(x=>[x.id,x.build.name]),[[a,'Первый'],[b,'Второй']]);
  assert.doesNotMatch(storage.value,/stacks|prices|fingerprint/);
  storage.value='{';
  assert.throws(()=>openLibrary(storage));
  assert.throws(()=>store.save(a,build,catalog));
  assert.equal(storage.value,'{');
});

test('v1 round trip, RU/EN and aliases, reject invalid fields, IDs, variants, ranks and malformed JSON',()=>{
  const text=exportBuild(build);
  assert.deepEqual(importBuild(text,catalog),build);
  for(const query of ['усил','INTENSIFY','сила'])assert.deepEqual(searchCollection(items,query),[mod]);
  for(const bad of ['{','a'.repeat(262145),text.replace('"version": 1','"version": 2'),
    text.replace('Boost','Missing'),text.replace('Boost','Frame'),text.replace('Frame','Boost'),
    text.replace('"rank": 3','"rank": 6'),text.replace('"rank": 3','"rank": -1'),
    text.replace('"polarity": "none"','"polarity": "invalid"'),text.replace('"name":','"stock": 1, "name":')])
    assert.throws(()=>importBuild(bad,catalog));
});

test('handoff to #9 by ID includes prior stock once and preserves larger and unrelated wishes',async()=>{
  const previous=[{id:'fish',quantity:7}];
  const missing=[{id:mod.id,quantity:2}];
  const goals=farmTargets(previous,missing,catalog);
  assert.deepEqual(goals,[...previous,{id:mod.id,quantity:3}]);
  assert.deepEqual(farmTargets(goals,[{id:mod.id,quantity:1}],catalog),goals);
  const data=await addBuildGoals({items:[]},goals,async()=>({items}));
  assert.equal(planFarm(data,goals).goals.find(g=>g.id===mod.id).missing,2);
  assert.deepEqual(data.items.map(x=>x.id),[mod.id]);
  await addBuildGoals(data,goals,()=>assert.fail('loaded known goals twice'));
});

test('farm requests only distinct missing asset IDs in bounded pages',async()=>{
  const requests=[];
  const goals=[{id:'guide:x'}, frame, mod, {id:'/Lotus/StoreItems/Boost'},
    ...Array.from({length:64},(_,i)=>({id:'/Lotus/Test'+i}))];
  const data=await addBuildGoals({items:[frame]},goals,ids=>loadSnapshot(async(command,args)=>{
    requests.push([command,args]);
    return args.cursor ? {text:']}',cursor:null} : {text:'{"items":['+JSON.stringify(mod),cursor:'next'};
  },{ids}));
  assert.deepEqual(requests.map(([command,args])=>[command,args.ids?.length ?? args.cursor]),
    [['build_snapshot',64],['build_snapshot','next'],['build_snapshot',1],['build_snapshot','next']]);
  assert.deepEqual(requests.flatMap(([,args])=>args.ids ?? []),goals.slice(3).map(g=>g.id));
  assert.deepEqual(data.items.map(item=>item.id),[frame.id,mod.id]);
});

test('a saved farm goal hydrated from partial build stock has no known deficit or purchase cost',async()=>{
  const partial={...mod,stacks_complete:false};
  const goals=[{id:mod.id,quantity:3}];
  const data=await addBuildGoals({items:[]},goals,async()=>({items:[partial]}));
  const result=planFarm(data,goals).goals[0];
  assert.deepEqual([result.owned,result.missing,result.cost],[null,null,null]);
  assert.deepEqual(farmTargets([],goals,new Map([[mod.id,partial]])),[]);
});

test('legacy wrappers and case migrate by asset ID, including saved builds, imports, reserves and #9',async()=>{
  const wrapped = '/Lotus/StoreItems/Boost', differentlyCased = '/Lotus/boost';
  const legacy = {...build,equipment:[{...build.equipment[0],slots:[{...slot,id:wrapped}]}]};
  const storage=memory(), store=openLibrary(storage);
  storage.value=JSON.stringify([{id:'legacy',build:legacy}]);
  const reopened=resolveBuildIds(openLibrary(storage).list()[0].build,indexIds(items));
  assert.deepEqual(reopened,build);
  assert.deepEqual(importBuild(exportBuild(legacy),catalog),build);
  assert.deepEqual(reserveRows(reopened,evaluate(reopened,{items}),{[mod.id]:{'0':'stack'}}),
    [{id:mod.id,rank:0,quantity:1}]);

  const previous=[{id:wrapped,quantity:4},{id:differentlyCased,quantity:2},{id:'guide:x',quantity:1}];
  const goals=farmTargets(previous,[{id:mod.id,quantity:2}],catalog);
  assert.deepEqual(goals,[{id:mod.id,quantity:4},{id:'guide:x',quantity:1}]);
  // A native #9 item retains its recipe/data and ID, even when its catalog uses a wrapper.
  const routes={items:[{...mod,id:wrapped,owned:1,sources:[],recipe:{fixture:true}}]};
  await addBuildGoals(routes,goals,()=>assert.fail('native route already exists'));
  assert.equal(routes.items.length,1);
  const ids=indexIds(routes.items), resolved=resolveTargets(goals,ids);
  assert.equal(resolveId(mod.id,ids),wrapped);
  assert.deepEqual(resolved[0],{id:wrapped,quantity:4});
  assert.equal(planFarm(routes,resolved).goals[0].missing,3);
  // A mod absent from the native #9 catalog hydrates once, even for an old goal.
  const fresh=await addBuildGoals({items:[]},previous,async()=>({items}));
  assert.deepEqual(fresh.items.map(x=>x.id),[mod.id]);
  assert.equal(planFarm(fresh,resolveTargets(previous,indexIds(fresh.items))).goals[0].missing,3);
});

test('only allocated free copies go into preview, actual rank instead of requested rank',()=>{
  const keys={[mod.id]:{'0':'rank0'}};
  const report=evaluate(build,{items});
  assert.deepEqual(reserveRows(build,report,keys),[{id:mod.id,rank:0,quantity:1}]);
  assert.deepEqual(reserveRows(build,report,keys,{[mod.id]:{'0':1}}),[]);
  assert.deepEqual(reserveRows(build,report,{}),[]);
});

test('paged snapshot is allowed through Electron without opening write access',async()=>{
  const calls=[];
  const engine={request:async(command,args)=>{
    calls.push([command,args]);
    return args.cursor?{text:']}',cursor:null}:{text:'{"items":[',cursor:'next'};
  }};
  const data=await loadSnapshot(async(c,a)=>(await ipc.forwardApiCall(engine,c,a)).data);
  assert.deepEqual(data,{items:[]});
  assert.deepEqual(calls,[['build_snapshot',{}],['build_snapshot',{cursor:'next'}]]);
  assert.equal(ipc.API.has('build_reserve'),false);
});
