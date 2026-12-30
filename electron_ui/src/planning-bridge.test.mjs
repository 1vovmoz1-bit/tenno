import test from 'node:test';
import assert from 'node:assert/strict';
import {collectionReader,reserveNeeds,preferences,warmPlanningCatalog} from './features/planning-bridge.mjs';
import {craftMenu,searchCollection} from './features/collection-crafting/labels.mjs';
import {planCrafts} from './features/collection-crafting/planner.mjs';

test('leaving cancels only the active read and a late reply cannot replace the revalidated cache', async () => {
  const calls = [];
  let finish;
  const first = collectionReader(async (command, args) => {
    assert.equal(command, 'collection_snapshot');
    calls.push(args);
    if (!args.cancel) return new Promise(resolve => { finish = resolve; });
  });
  const pending = first.read();
  first.close();
  assert.deepEqual(calls[1], {planner:true, request:calls[0].request, cancel:true});
  const updated = {items:[{id:'ore'}], version:'new'};
  const next = collectionReader(async () => updated);
  assert.equal(await next.read(), updated);
  finish({items:[], version:'old'});
  await assert.rejects(pending, {name:'AbortError'});
  const warm = collectionReader(async (_, args) => {
    assert.equal(args.known, 'new');
    return {unchanged:true};
  });
  assert.equal(await warm.read(), updated);
});

test('farm and goals share compact catalog warmup without affecting planner reads', async () => {
  const prior = globalThis.window;
  const calls = [];
  let finish;
  globalThis.window = {tenno:{call(command,args) {
    calls.push({command,args});
    return new Promise(resolve => {finish=resolve;});
  }}};
  try {
    const first = warmPlanningCatalog(), second = warmPlanningCatalog();
    assert.equal(first,second);
    assert.deepEqual(calls,[{command:'collection_snapshot',args:{warm_only:true}}]);
    finish({ok:true,data:{count:12,failed:[],stale:[]}});
    assert.deepEqual(await first,{count:12,failed:[],stale:[]});
    const retry = warmPlanningCatalog();
    assert.notEqual(retry,first);
    assert.equal(calls.length,2);
    finish({ok:true,data:{count:0,failed:['Primary'],stale:[]}});
    assert.equal((await retry).count,0);
  } finally {globalThis.window=prior;}
});

test('reserve only original stock used across nested recipes, not missing parts or produced surplus',()=>{
  const build=(id,quantity,ingredients,output=1)=>({id,name:id,quantity,recipe:{ingredients,output}});
  const part=(id,quantity)=>({id,quantity});
  const items=[build('product',0,[part('alloy',2),part('alloy',1),part('lost',5),part('non-sale',1)]),
    build('alloy',1,[part('ore',3)],2),part('ore',2),part('lost',0),part('non-sale',4)];
  const plan=planCrafts(items,[part('product',1)]);
  assert.deepEqual(reserveNeeds(plan,new Map(items.map(item=>[item.id,item])),
    {alloy:'a',ore:'o',lost:'l'}),{alloy:1,ore:2});
});

test('damaged local plan is never silently overwritten',()=>{
  let written=false,warning='';
  const store=preferences({getItem:()=>'{',setItem:()=>{written=true;}},'key',Boolean,text=>warning=text);
  assert.ok(warning);
  store.save(['desired']);
  assert.deepEqual(store.values,['desired']);
  assert.equal(written,false);
});

test('craft menu lists one recipe, not individual drops, and keeps output stock separate',()=>{
  const rows=[
    {id:'gun',kind:'item',name_en:'Braton Prime',name_ru:'Брэйтон Прайм',quantity:0,
      recipe:{ingredients:[{id:'bp',quantity:1},{id:'stock',quantity:1}]}},
    {id:'bp',kind:'blueprint',name_en:'Blueprint',quantity:2},
    {id:'stock',kind:'component',name_ru:'Приклад',quantity:1},
    {id:'other',kind:'item',name_ru:'Без рецепта'},
  ];
  const menu=craftMenu(new Map(rows.map(row=>[row.id,row])));
  assert.deepEqual(menu.map(item=>item.id),['gun']);
  assert.equal(menu[0].blueprint.quantity,2);
  assert.equal(menu[0].quantity,0);
  for(const name of ['Braton Prime Blueprint','чертеж брэйтон','Брэйтон Прайм'])
    assert.equal(searchCollection(menu,name).length,1);
  assert.equal(searchCollection(menu,'приклад').length,0);
});
