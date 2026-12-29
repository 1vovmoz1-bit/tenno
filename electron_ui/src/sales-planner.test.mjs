import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

// Exercise the actual Svelte handlers with an isolated IPC stub. Never start a WFM client.
const source=readFileSync(new URL('./App.svelte',import.meta.url),'utf8');
function fixture(){
  const calls=[];
  let number=0;
  const ctx={
    busy:'',publishing:false,confirmed:'',prepared:[],preparedId:'',salesPlan:null,
    page:'Инвентарь',preparedWarning:'',notice(){},fetchOrders:async()=>{},
    async request(cmd,args){
      calls.push([cmd,JSON.parse(JSON.stringify(args))]);
      if(cmd==='publish_prepared')return {results:[]};
      if(args.offset)return {rows:[{key:'last'}]};
      return {plan_id:String(++number),can_publish:true,drafts:[{key:'first'}],
        rows:[{key:'first'}],row_count:2};
    }
  };
  runInNewContext(source.slice(source.indexOf('  function closePlanner('),source.indexOf('  async function publish(){')),ctx);
  return {ctx,calls};
}

test('planning and paging are read-only and confirmation follows the current plan',async()=>{
  const {ctx,calls}=fixture();
  assert.ok(await ctx.openPlanner());
  assert.equal(ctx.salesPlan.rows.at(-1).key,'last');
  assert.deepEqual(calls[1],['plan',{plan_id:'1',offset:1}]);
  await ctx.publishPlan();
  await ctx.openPlanner({limit:3});
  await ctx.publishPlan();
  assert.ok(calls.every(([command])=>command==='plan'));
  await ctx.publishPlan();
  await ctx.publishPlan();
  assert.deepEqual(calls.filter(([command])=>command==='publish_prepared'),[
    ['publish_prepared',{confirm:true,plan_id:'2'}]
  ]);
  assert.equal(ctx.salesPlan,null);
});

test('failed recalculation cannot send a previously confirmed batch',async()=>{
  const {ctx,calls}=fixture();
  await ctx.openPlanner();
  await ctx.publishPlan();
  ctx.request=async()=>null;
  ctx.error='Нет связи с WFM';
  assert.equal(await ctx.openPlanner({limit:7}),false);
  assert.equal(ctx.salesPlan.can_publish,false);
  assert.equal(ctx.preparedId,'');
  assert.equal(ctx.confirmed,'');
  assert.ok(calls.every(([command])=>command==='plan'));
});


test('a stale Requiem preview remains read-only even with two clicks',async()=>{
  const {ctx,calls}=fixture();
  ctx.request=async(cmd)=>{
    calls.push(cmd);
    return {plan_id:'stale',can_publish:false,drafts:[{key:'test'}],warning:'Синхронизируй инвентарь'};
  };
  await ctx.plan('requiem');
  assert.equal(ctx.prepared.length,1);
  assert.match(ctx.preparedWarning,/Синхронизируй/);
  await ctx.publishPlan();
  await ctx.publishPlan();
  assert.deepEqual(calls,['plan']);
});

test('sales, sets and orders show Russian names and find English originals and aliases',async()=>{
  const {tradeName,tradeMatches,publicationResult}=await import('./trade-labels.mjs');
  const row={name:'Wukong Prime',name_en:'Wukong Prime',name_ru:'Вуконг Прайм',
    aliases:['Царь обезьян'],slug:'unrelated_slug'};
  assert.equal(tradeName(row),'Вуконг Прайм');
  for(const query of ['WUKONG prime','вуконг Прайм','царь обезьян']) {
    assert.ok(tradeMatches(row,query));
    assert.ok(tradeMatches({name:'Комплект',parts:[row]},query));
  }
  assert.equal(tradeName({name:'unrelated_slug',slug:'unrelated_slug'}),'Неизвестный предмет');
  assert.equal(tradeName({name:'unrelated_slug',name_en:'Wukong Prime'}),'Wukong Prime');
  assert.equal(publicationResult({...row,status:'published',note:'technical-id'}),'Вуконг Прайм — Выставлено');
});
