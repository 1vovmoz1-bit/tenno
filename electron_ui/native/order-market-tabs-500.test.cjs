'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'../src/App.svelte'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'../src/theme.css'),'utf8');
const orders=src.slice(src.indexOf("{:else if page==='Мои ордера'}"),src.indexOf("{:else if page==='Аналитика'}"));
test('one-click order row and compact 3-seller market data',()=>{
  assert.match(orders,/ux-selectable-order-row.*onclick=\{\(\)=>pickOrder\(o\)\}/s);
  assert.match(orders,/orderMarket\.sell_orders\.slice\(0,3\)/);
  assert.doesNotMatch(orders,/orderMarket\.buy_orders|orderMarket\?\.average_sell/);
  assert.match(orders,/orderAction\('update'\)/);
  assert.doesNotMatch(orders,/showGameInfo\(\{kind:'order'/);
});
test('selected order animates and trade mutation is still confirmed',()=>{
  assert.match(orders,/\{#key selectedOrder.id\}[\s\S]*ux-order-panel-animate/);
  assert.match(css,/tenno-order-swap-500 500ms/);
  assert.match(src,/if\(confirmed!==action\)/);
});
test('double click bypasses price FIFO and updates selected card',()=>{
  assert.match(src,/window\.tenno\.call\('price_urgent',\{key:item\.key,quote_only:true\}\)/);
  assert.match(src,/window\.tenno\.call\('order_market',\{id:o\.id\}\)/);
});
