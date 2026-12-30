'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const file=path.resolve(__dirname,'../src/App.svelte');
const ui=fs.readFileSync(file,'utf8');
const css=fs.readFileSync(path.resolve(__dirname,'../src/theme.css'),'utf8');
const inventory=ui.slice(ui.indexOf("{:else if page==='Инвентарь'}"),ui.indexOf("{:else if page==='Мои ордера'}"));
const orders=ui.slice(ui.indexOf("{:else if page==='Мои ордера'}"),ui.indexOf("{:else if page==='Аналитика'}"));
const analysis=ui.slice(ui.indexOf("{:else if page==='Аналитика'}"),ui.indexOf("{:else if page==='Реликвии и события'}"));
test('card-only inventory and live WFM publication safety preserved',()=>{
 assert.match(inventory,/ux-card-grid ux-inventory-only-cards/);
 assert.match(inventory,/WF WIKI/);
 assert.doesNotMatch(inventory,/Режимы инвентаря/);
 assert.match(inventory,/onclick=\{publish\}/);
 assert.match(ui,/let inventoryPublishReady=\$derived\(/);
 assert.match(ui,/!!selected\.slug && !!selected\.market_id/);
 assert.match(inventory,/disabled=\{!inventoryPublishReady\}/);
 assert.doesNotMatch(inventory,/Старый снимок:|Обмениваемость:|ux-inventory-permissions/);
 assert.doesNotMatch(ui,/confirmCachedStock|allowUnverified|stock_confirmed:confirmCachedStock/);
 assert.match(ui,/if\(state\.cached_inventory \|\| selected\.tradable!==true\)remindStock\(\)/);
 assert.match(ui,/stockToastTimer=setTimeout\(\(\)=>\{stockToast=false;stockToastTimer=null;\},8000\)/);
 assert.match(ui,/stockToast\}\s*<div class="tenno-stock-toast"/);
 assert.match(css,/\.tenno-stock-toast\{position:fixed;/);
 assert.match(ui,/\{#if route==='items'\}\s*<div class="tt-header-actions">\s*<button onclick=\{helperSync\}/);
});
test('orders modes preserve backend-backed editing and double confirmation',()=>{
 for(const x of ["orderMode==='table'","orderMode==='status'","orderAction('update')","orderMarket.sell_orders.slice(0,3)"])
  assert.ok(orders.includes(x),x);
 assert.ok(ui.includes("if(confirmed!==action)"));
 assert.ok(ui.includes("orderAction('close')"), 'closing remains available in overview mini panel');
 assert.ok(ui.includes("orderAction('delete')"), 'deleting remains available in overview mini panel');
 assert.ok(!orders.includes('orderMarket?.average_sell'));
 assert.ok(!orders.includes('showGameInfo({kind:\'order\''));
});
test('analytics separates confirmed trades from market closed-order statistics',()=>{
 for(const x of ["['summary','Сводка']","['sales','Продажи']","['purchases','Покупки']","['profit','Прибыль']",'onclick={marketStats}','onclick={saveCost}'])
  assert.ok(analysis.includes(x),x);
 assert.match(analysis,/Это не подтверждённые сделки/);
 assert.match(analysis,/известной себестоимостью/);
});
test('Wukong styles scoped to new pages and old global nav stays intact',()=>{
 assert.ok(ui.includes('class:ux-workspace='));
 assert.match(css,/\.ux-workspace \.workspace/);
 assert.match(css,/\.ux-feature-panel::after/);
 assert.equal(require('../src/navigation.mjs').routes.get('items').section.icon,'inventory');
});
