'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'../src/App.svelte'),'utf8');
test('cycle countdown only uses a future verified expiry',()=>{
  assert.match(src,/Number\(cycle\.expiry\)>clockNow/);
  assert.doesNotMatch(src,/if\(seconds<=0\)return 'обновление…'/);
});
test('worldstate request failure is shown locally and preserves last snapshot',()=>{
  const text=src.slice(src.indexOf('async function fetchWorld'),src.indexOf('async function copyReply'));
  assert.match(text,/worldError=http\?/);
  assert.match(text,/mergeWorldSnapshots\(world,incoming,clockNow\)/);
  assert.doesNotMatch(text,/notice\(e\.message,true\)/);
  assert.match(src,/class:cycle-warning=\{!!\(worldError\|\|worldStatus\(world,clockNow\)\)\}/);
});
function fixture(){
  const {mainCycleNames,mergeWorldSnapshots,worldStatus}=require('../src/worldstate-view.mjs');
  const {routes}=require('../src/navigation.mjs');
  const feed={cycles:mainCycleNames.map(({key})=>({key,state:'Day',expiry:1200})),
    fissures:[{expiry:1010}]};
  const ctx={
    routes,mergeWorldSnapshots,worldStatus,feed,world:{},farmWorld:null,worldRefreshing:false,
    worldError:'',clockNow:1000,now:1000000,Date:{now:()=>ctx.now},navigationRevision:0,
    state:{},route:'overview',orderDialog:null,workspaceElement:null,closeOverviewOrder(){},isDesktop:()=>true,notice(){},
    calls:0,reply:()=>({ok:true,data:feed}),
    window:{tenno:{call(name){assert.equal(name,'world');ctx.calls++;return ctx.reply();}}}
  };
  require('node:vm').runInNewContext(src.slice(src.indexOf('let worldRequest='),
    src.indexOf('async function diagnosticsAction(')),ctx);
  return ctx;
}
test('routes, sessions and events reuse a successful feed for less than a minute',async()=>{
  const ctx=fixture();
  await ctx.choosePage('routes');
  ctx.now+=1500;
  await ctx.choosePage('sessions');
  ctx.now+=58499;
  await ctx.choosePage('events');
  assert.equal(ctx.calls,1);
  assert.equal(ctx.farmWorld,ctx.feed);
  assert.equal(ctx.world.cycles[0].expiry,1200);
  ctx.now++;
  await ctx.choosePage('routes');
  assert.equal(ctx.calls,2);
  assert.equal(ctx.world.fissures.length,0);
});
test('manual and timed refresh bypass navigation cache and concurrent callers await the result',async()=>{
  const ctx=fixture();
  await ctx.fetchWorld(true);
  const deferred=Promise.withResolvers();
  ctx.reply=()=>deferred.promise;
  const manual=ctx.fetchWorld();
  const timed=ctx.fetchWorld(true);
  const navigation=ctx.choosePage('sessions');
  assert.equal(ctx.calls,2);
  assert.equal(ctx.worldRefreshing,true);
  ctx.now+=19000;
  deferred.resolve({ok:true,data:ctx.feed});
  await navigation;
  assert.equal(ctx.world.fissures.length,0);
  assert.equal(ctx.clockNow,1019);
  assert.equal(await timed,await manual);
  assert.equal(ctx.worldRefreshing,false);
  await ctx.fetchWorld(true);
  assert.equal(ctx.calls,3);
});
test('expired cycles, failures and incomplete responses allow immediate retry',async()=>{
  const ctx=fixture();
  ctx.feed.cycles[0].expiry=1001;
  await ctx.choosePage('routes');
  ctx.now+=1000;
  ctx.reply=()=>({ok:false,error:'HTTP 503'});
  await ctx.choosePage('sessions');
  assert.match(ctx.worldError,/503/);
  assert.equal(ctx.world.cycles[0].expiry,1001);
  ctx.reply=()=>({ok:true,data:{cycles:ctx.feed.cycles.slice(1)}});
  await ctx.choosePage('routes');
  await ctx.choosePage('events');
  assert.equal(ctx.calls,4);
});
