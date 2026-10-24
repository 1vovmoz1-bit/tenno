'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const file=path.resolve(__dirname,'../src/App.svelte');
const ui=fs.readFileSync(file,'utf8');
const css=fs.readFileSync(path.resolve(__dirname,'../src/theme.css'),'utf8');
const inventory=ui.slice(ui.indexOf("{:else if page==='Инвентарь'}"),ui.indexOf("{:else if page==='Мои ордера'}"));
const orders=ui.slice(ui.indexOf("{:else if page==='Мои ордера'}"),ui.indexOf("{:else if page==='Торговые обращения'}"));
const analysis=ui.slice(ui.indexOf("{:else if page==='Аналитика'}"),ui.indexOf("{:else if page==='Реликвии и события'}"));
test('card-only inventory and live WFM publication safety preserved',()=>{
 assert.match(inventory,/ux-card-grid ux-inventory-only-cards/);
 assert.match(inventory,/WF WIKI/);
 assert.doesNotMatch(inventory,/Режимы инвентаря/);
 assert.match(inventory,/onclick=\{publish\}/);
 assert.match(inventory,/disabled=\{!inventoryPublishReady\}/);
 assert.match(ui,/let inventoryPublishReady=\$derived\(/);
 assert.match(ui,/state\.verified \|\| \(state\.cached_inventory && confirmCachedStock\)/);
 assert.match(ui,/if\(confirmed!=='publish'\)/);
 assert.match(ui,/stock_confirmed:confirmCachedStock/);
 assert.match(inventory,/onclick=\{helperSync\}/);
});
test('orders modes preserve backend-backed editing and double confirmation',()=>{
 for(const x of ["orderMode==='table'","orderMode==='status'","orderAction('update')","orderDetailMode==='sell'","orderDetailMode==='buy'"])
  assert.ok(orders.includes(x),x);
 assert.ok(ui.includes("if(confirmed!==action)"));
 assert.ok(ui.includes("orderAction('close')"), 'closing remains available in overview mini panel');
 assert.ok(ui.includes("orderAction('delete')"), 'deleting remains available in overview mini panel');
 assert.ok(orders.includes('orderMarket?.average_sell'));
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
 assert.ok(ui.includes("{name:'Инвентарь',icon:'▦'}"));
});
