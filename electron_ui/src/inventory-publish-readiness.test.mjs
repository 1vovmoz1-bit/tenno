import test from 'node:test';
import assert from 'node:assert/strict';
import {publishBlockReason,canPublishItem,publicationPayload,samePublication} from './inventory-publish-readiness.mjs';
import fs from 'node:fs';
import {modFrameFamily,modRequiemCharges} from './mod-card-theme.mjs';
const state={connected:true,verified:true,cached_inventory:false};
const item={slug:'jahuu',market_id:'verified-market-id',quantity:4,
  category:'requiem',charges:null,publish_eligible:true};
test('unknown charges warn but do not disable sale',()=>{
  assert.equal(publishBlockReason(item,state,8,1),'');
  assert.equal(canPublishItem(item,state,8,1),true);
});
test('read-only price refresh does not block, sync and publishing do',()=>{
  assert.equal(publishBlockReason(item,state,8,1,{busy:'Загрузка WFM',busyCommand:'price_urgent'}),'');
  assert.match(publishBlockReason(item,state,8,1,{busy:'Синхронизация',busyCommand:'sync_helper'}),/Заверши/);
  assert.match(publishBlockReason(item,state,8,1,{publishing:true}),/выполняется/);
});
test('exact market ID, stock and backend eligibility remain mandatory',()=>{
  assert.match(publishBlockReason(item,{...state,cached_inventory:true,verified:false},8,1),/синхронизируй/);
  assert.match(publishBlockReason({...item,market_id:''},state,8,1),/ID/);
  assert.match(publishBlockReason({...item,publish_eligible:false,publish_block_reason:'Нельзя обменять'},state,8,1),/Нельзя/);
  assert.match(publishBlockReason(item,state,8,5),/Количество/);
});
test('single batch charge warning and dedicated publish gate are wired to UI',()=>{
  const ui=fs.readFileSync(new URL('./App.svelte',import.meta.url),'utf8');
  assert.match(ui,/preparedKind==='requiem' && skipped\.some\(d=>String\(d\.reason\|\|''\)\.startsWith\('Заряды не удалось'\)/);
  assert.match(ui,/modFrame\.family==='requiem' && modRequiemCharges\(selected\)===null\}\s*<small class="ux-warning">Заряды Реквием-мода не определены\./);
  assert.equal(modFrameFamily(item),'requiem');
  for(const charges of [null,undefined,-1,4,0.5,'3']) assert.equal(modRequiemCharges({...item,charges}),null);
  for(const charges of [0,1,2,3]) assert.equal(modRequiemCharges({...item,charges}),charges);
  assert.match(ui,/publishing=true/);
  assert.match(ui,/inventoryPublishReason=\$derived\(publishBlockReason/);
  assert.doesNotMatch(ui,/12 раз|подтверди заряды каждого/);
});

test('local reserve changes invalidate a review and reload the selected inventory row',async()=>{
  const {runInNewContext}=await import('node:vm');
  const app=fs.readFileSync(new URL('./App.svelte',import.meta.url),'utf8');
  const selected={...item,key:'mod',item_reserve_limit:2};
  assert.equal(publishBlockReason(selected,state,8,2),'');
  assert.match(publishBlockReason(selected,state,8,3),/резерв.*2/);
  const requested=[];
  const ctx={demandRevision:0,page:'Инвентарь',selected,prepared:[],salesPlan:null,
    publishConfirmation:{ticket:'pending'}, x:{event:'inventory_changed'},
    loadSelectedDetail:row=>requested.push(row.key)};
  runInNewContext(app.slice(app.indexOf("      if(x.event==='ready')"),app.indexOf("      if(x.event==='public_cache')")),ctx);
  assert.equal(ctx.publishConfirmation,null);
  assert.equal(ctx.demandRevision,1);
  assert.deepEqual(requested,['mod']);
  assert.equal(canPublishItem(ctx.selected,state,8,1),false);
});

test('a game sale invalidates the single-item review and blocks another until sync',async()=>{
  const {runInNewContext}=await import('node:vm');
  const app=fs.readFileSync(new URL('./App.svelte',import.meta.url),'utf8');
  const reason='После игрового обмена синхронизируй инвентарь заново.';
  const ctx={demandRevision:0,page:'Инвентарь',state:{...state},prepared:[],salesPlan:null,
    publishConfirmation:{ticket:'pending'},
    x:{event:'game_trade',value:{sell_block_reason:reason}}};
  const handler=app.slice(app.indexOf("      if(x.event==='ready')"),app.indexOf("      if(x.event==='public_cache')"));
  runInNewContext(handler,ctx);
  assert.equal(publishBlockReason(item,ctx.state,8,1),reason);
  assert.equal(ctx.publishConfirmation,null);
  ctx.state={...state};
  ctx.publishConfirmation={ticket:'next'};
  ctx.x={event:'orders_changed'};
  runInNewContext(handler,ctx);
  assert.equal(ctx.publishConfirmation,null);
  assert.equal(ctx.demandRevision,2);
  assert.equal(publishBlockReason(item,ctx.state,8,1),'');
});

test('confirmation binds the exact listing, not the next automatic quote',()=>{
  const selected={key:'mod-1'};
  const pending=publicationPayload(selected,70,2);
  assert.deepEqual(pending,{key:'mod-1',platinum:70,quantity:2});
  assert.equal(samePublication(pending,publicationPayload(selected,10,2)),false);
  assert.equal(samePublication(pending,publicationPayload(selected,'70','2')),true);
  assert.equal(samePublication(pending,publicationPayload(selected,70,1)),false);
  assert.equal(samePublication(pending,publicationPayload({key:'mod-2'},70,2)),false);
  assert.equal(samePublication(pending,publicationPayload(null,70,2)),false);
});

test('price refresh between clicks requires a new confirmation and exactly one write',async()=>{
  const {runInNewContext}=await import('node:vm');
  const app=fs.readFileSync(new URL('./App.svelte',import.meta.url),'utf8');
  const writes=[];
  // The extracted handler runs on a mounted inventory route; quote changes do not navigate.
  const ctx={route:'items',navigationRevision:0,publicationPayload,samePublication,selected:{key:'mod-1',tradable:true},
    state:{},inventoryPublishReady:true,publishing:false,platinum:70,quantity:2,
    publishConfirmation:null,notice(){},applyMarketResult(){},
    request:async(cmd,payload)=>{assert.equal(cmd,'market_preview');return {ticket:'price-'+payload.platinum};},
    window:{tenno:{call:async(cmd,payload)=>{writes.push([cmd,payload]);return {ok:true,data:{}};}}}};
  runInNewContext(app.slice(app.indexOf('  async function publish(){'), app.indexOf('  async function orderAction(')),ctx);
  await ctx.publish();
  ctx.platinum=10;
  await ctx.publish();
  assert.equal(writes.length,0);
  await ctx.publish();
  assert.deepEqual(JSON.parse(JSON.stringify(writes)),[['market_confirm',{ticket:'price-10',confirmed:true}]]);
});

test('late inventory updates leave order fields alone and order changes require reconfirmation',async()=>{
  const {runInNewContext}=await import('node:vm');
  const app=fs.readFileSync(new URL('./App.svelte',import.meta.url),'utf8');
  const writes=[];
  // The order editor remains on the same route while the selected order and its values change.
  const ctx={route:'orders',navigationRevision:0,page:'Мои ордера',selectedOrder:{id:'a'},platinum:70,quantity:1,confirmed:'',
    staleOrdersWarning:'',overviewOrderSaveReady:true,confirmedOrder:null,notice(){},
    busy:'',wfmItemUrl:()=>'',tick:async()=>{},orderDialog:{open:false,close(){this.open=false;},showModal(){this.open=true;}},
    applyMarketResult(result){ctx.staleOrdersWarning=result.refresh_warning;},
    request:async(cmd,payload)=>{
      if(cmd==='market_preview')return {ticket:[payload.id,payload.platinum,payload.quantity].join('/')};
      writes.push([cmd,payload]);return {refresh_warning:'stale'};
    }};
  runInNewContext(app.slice(app.indexOf('  function syncSuggestedSalePrice'),app.indexOf('  function loadInventoryPeers')),ctx);
  runInNewContext(app.slice(app.indexOf('  async function orderAction('),app.indexOf('  async function autoSwitch(')),ctx);
  await ctx.orderAction('update');
  ctx.syncSuggestedSalePrice({sell:10});
  assert.equal(ctx.platinum,70);
  ctx.platinum=10;
  await ctx.orderAction('update');
  ctx.quantity=3;
  await ctx.orderAction('update');
  ctx.selectedOrder={id:'b'};
  await ctx.orderAction('update');
  assert.equal(writes.length,0);
  await ctx.orderAction('update');
  assert.deepEqual(JSON.parse(JSON.stringify(writes)),[['market_confirm',{ticket:'b/10/3',confirmed:true}]]);
  await ctx.orderAction('update');await ctx.orderAction('update');
  assert.equal(writes.length,1);
});
