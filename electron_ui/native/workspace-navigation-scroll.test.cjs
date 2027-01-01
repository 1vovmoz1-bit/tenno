'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const app = fs.readFileSync(path.join(__dirname, '../src/App.svelte'), 'utf8');

const {routes,sections}=require('../src/navigation.mjs');
function navigationContext() {
  const start = app.indexOf('  async function choosePage(');
  const end = app.indexOf('  async function diagnosticsAction(action)', start);
  assert.ok(start !== -1 && end > start, 'navigation handler is available');
  const context = {
    routes, route: 'overview', keyword: 'old', confirmed: 'old',
    quantity: 1, platinum: 1, inactiveEditor: {quantity:1, platinum:1},
    navigationRevision: 0, confirmedOrder: null, publishConfirmation: null,
    orderDialog: {open:false,close(){this.open=false;}},
    workspaceElement: {scrollTop: 235},
    state: {connected: false}, world: {cycles: [{name: 'Earth'}]},
    closeOverviewOrder() {},
    isDesktop: () => false,
    async fetchOrders() {}, async fetchStats() {}, async fetchWorld() {},
  };
  vm.runInNewContext(app.slice(start, end) + '\nthis.navigate = choosePage;', context);
  return context;
}

test('all tab transitions return shared workspace scroll to the page header', async () => {
  const context = navigationContext();
  for (const name of routes.keys()) {
    context.workspaceElement.scrollTop = 235;
    await context.navigate(name);
    assert.equal(context.workspaceElement.scrollTop, 0, `${name} begins at top`);
    assert.equal(context.route, name);
  }
});

test('switching between orders and inventory preserves the two different prices and quantities', async () => {
  const context = navigationContext();
  await context.navigate('items');
  Object.assign(context, {quantity:2, platinum:11});
  await context.navigate('collection');
  await context.navigate('orders');
  Object.assign(context, {quantity:7, platinum:43});
  await context.navigate('items');
  await context.navigate('items');
  assert.deepEqual([context.quantity, context.platinum], [2, 11]);
  await context.navigate('overview');
  assert.deepEqual([context.quantity, context.platinum], [7, 43]);
  await context.navigate('orders');
  assert.deepEqual([context.quantity, context.platinum], [7, 43]);
});

test('workspace binding and relic shortcut use the same navigation reset', () => {
  assert.match(app, /<main class="workspace" bind:this=\{workspaceElement\}>/);
  assert.match(app, /onclick=\{\(\)=>\{choosePage\('items'\);category='relics';\}\}/);
});

test('each destination has a unique ID and loads only its own dependencies',async()=>{
  const ids=sections.flatMap(section=>(section.tabs??[section]).map(tab=>tab.id));
  assert.equal(routes.size,ids.length);
  assert.deepEqual(ids,[
    'overview','events','items','collection','market','orders','history','rivens',
    'builds','relics','routes','sessions','loot','valuation','deals','catalog','goals',
    'signal','ocr','trade-settings','journal'
  ]);
  const context=navigationContext();
  context.state.connected=true;
  const calls=[];
  for(const name of ['fetchWorld','fetchOrders','fetchStats'])context[name]=()=>calls.push(name);
  for(const id of ids){
    await context.navigate(id);
    const expected=['overview','orders'].includes(id)?['fetchOrders']:
      ['events','routes','sessions'].includes(id)?['fetchWorld']:
      id==='deals'?['fetchStats']:[];
    assert.deepEqual(calls.splice(0),expected,id);
  }
  await context.navigate('routes','/Lotus/Target');
  assert.equal(context.buildFarmId,'/Lotus/Target');
  await context.navigate('loot');
  assert.equal(context.buildFarmId,'');
});

test('navigation clears existing order and publication reviews, including same route', async () => {
  const context = navigationContext();
  context.route = 'items';
  context.orderDialog.open = true;
  context.confirmedOrder = {ticket:'old order'};
  context.publishConfirmation = {ticket:'old sale'};
  await context.navigate('items');
  assert.equal(context.navigationRevision, 1);
  assert.equal(context.confirmedOrder, null);
  assert.equal(context.publishConfirmation, null);
  assert.equal(context.confirmed, '');
  assert.equal(context.orderDialog.open, false);
});

test('obsolete overview transition cannot request world data after another route takes over', async () => {
  const context = navigationContext();
  context.state.connected = true;
  context.world = {cycles:[]};
  let finishOrders;
  let worldCalls = 0;
  context.fetchOrders = () => new Promise(resolve => finishOrders = resolve);
  context.fetchWorld = () => worldCalls++;
  const overview = context.navigate('overview');
  await context.navigate('market');
  finishOrders();
  await overview;
  assert.equal(context.route, 'market');
  assert.equal(worldCalls, 0);
});

function attachHandler(context, name, next) {
  const start = app.indexOf('  async function '+name+'(');
  const end = app.indexOf('  '+next, start);
  assert.ok(start !== -1 && end > start);
  vm.runInNewContext(app.slice(start,end)+'\nthis.'+name+' = '+name+';',context);
}
test('in-flight inventory preview cannot restore consent after leaving and reentering inventory', async () => {
  const context = navigationContext();
  let resolvePreview, writes = 0;
  Object.assign(context, {
    route:'items', selected:{key:'exact item',tradable:true}, platinum:20,quantity:1,
    publishing:false, inventoryPublishReady:true,
    publicationPayload:(item,price,quantity)=>({key:item.key,platinum:price,quantity}),
    samePublication:(a,b)=>a?.key===b?.key&&a?.platinum===b?.platinum&&a?.quantity===b?.quantity,
    request:command=>{assert.equal(command,'market_preview');return new Promise(resolve=>resolvePreview=resolve);},
    window:{tenno:{call(){writes++;}}}
  });
  attachHandler(context,'publish','async function orderAction');
  const pending = context.publish();
  await context.navigate('market');
  await context.navigate('items');
  resolvePreview({ticket:'first',summary:'old review'});
  await pending;
  assert.equal(context.publishConfirmation,null);
  assert.equal(writes,0);
  // A new explicit review on the still-active route remains possible.
  const fresh = context.publish();
  resolvePreview({ticket:'new review',summary:'new sale'});
  await fresh;
  assert.equal(context.publishConfirmation.ticket,'new review');
  assert.equal(writes,0);
});
test('in-flight order preview cannot reopen a dialog after leaving and reentering orders', async () => {
  const context = navigationContext();
  let resolvePreview, dialogs=0;
  Object.assign(context, {
    route:'orders', selectedOrder:{id:'exact'}, quantity:1,platinum:10,
    busy:'', staleOrdersWarning:'', overviewOrderSaveReady:true,
    request:command=>{assert.equal(command,'market_preview');return new Promise(resolve=>resolvePreview=resolve);},
    wfmItemUrl:()=>'', tick:async()=>{},
    orderDialog:{open:false,showModal(){this.open=true;dialogs++;},close(){this.open=false;}}
  });
  attachHandler(context,'orderAction','function cancelOrder');
  const pending = context.orderAction('delete');
  await context.navigate('market');
  await context.navigate('orders');
  resolvePreview({ticket:'first'});
  await pending;
  assert.equal(context.confirmedOrder,null);
  assert.equal(context.confirmed,'');
  assert.equal(dialogs,0);
});

test('exchange shortcut stops after the user leaves the orders destination', async () => {
  const context = navigationContext();
  let finishOrders, picked=0, reviews=0;
  Object.assign(context,{
    state:{connected:true}, busy:'', closeSuggestion:{id:'matching',quantity:1,evidence:{}},
    orders:[{id:'matching'}], pickOrder:()=>picked++, orderAction:async()=>reviews++,
    choosePage:(...args)=>context.navigate(...args), fetchOrders:()=>new Promise(resolve=>finishOrders=resolve)
  });
  attachHandler(context,'reviewExchange','async function autoSwitch');
  const pending = context.reviewExchange();
  await context.navigate('market');
  finishOrders();
  await pending;
  assert.equal(context.route,'market');
  assert.equal(picked,0);
  assert.equal(reviews,0);
});

test('exact trade stays inline, previews once and consumes ticket only on confirmation', async () => {
  const calls=[];
  const expected={id:'match',quantity:5,type:'buy'};
  const context={
    busy:'', staleOrdersWarning:'', $state:{snapshot:x=>x},
    closeSuggestion:{id:'match',quantity:2,evidence:{exchange:'success',price:40,quick_order:expected}},
    request:async(command,args)=>{calls.push({command,args});return {ticket:'one'};},
    applyMarketResult:()=>{}
  };
  attachHandler(context,'reviewExchange','async function autoSwitch');
  await context.reviewExchange();
  assert.equal(calls.length,1);
  assert.equal(calls[0].command,'market_preview');
  assert.equal(calls[0].args.expected,expected);
  assert.equal(calls[0].args.actual_total,40);
  assert.equal(calls[0].args.exchange,'success');
  assert.equal(calls[0].args.desk,true);
  await context.reviewExchange();
  await context.reviewExchange();
  assert.equal(calls.length,2);
  assert.equal(calls[1].command,'market_confirm');
  assert.equal(calls[1].args.confirmed,true);
  assert.equal(calls[1].args.ticket,'one');
});
