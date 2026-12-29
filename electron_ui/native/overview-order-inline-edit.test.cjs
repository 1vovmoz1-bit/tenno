'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const ui=path.resolve(__dirname,'..');
const app=fs.readFileSync(path.join(ui,'src/App.svelte'),'utf8');
const styles=fs.readFileSync(path.join(ui,'src/theme.css'),'utf8');
const start=app.indexOf('<section class="command-panel overview-order-panel');
const end=app.indexOf('</section>',start);
const card=app.slice(start,end);

test('Overview has a single editable pair of price and quantity cards',()=>{
  assert.ok(start>=0&&end>start);
  assert.doesNotMatch(card,/overview-order-tabs|overview-order-fields|overviewOrderMode|Редактировать ордер →/);
  assert.match(card,/class="overview-order-metrics"[^>]+>/);
  assert.match(card,/class="overview-order-edit-metric"/);
  assert.match(card,/id="overview-order-price-input"[^>]+bind:value=\{platinum\}/);
  assert.match(card,/id="overview-order-quantity-input"[^>]+bind:value=\{quantity\}/);
  assert.match(card,/tenno-currency-icon-platinum/);
  assert.match(card,/onclick=\{\(\)=>orderAction\('update'\)\}/);
  assert.match(card,/disabled=\{!!staleOrdersWarning\|\|!!busy\|\|!overviewOrderSaveReady\}/);
  assert.match(card,/Подтвердить сохранение/);
  assert.doesNotMatch(app,/overviewOrderMode/);
});

test('Type and rank appear in the upper-right header without charges',()=>{
  const head=card.slice(0,card.indexOf('<div class="overview-order-body">'));
  assert.match(head,/class="overview-order-head-meta"/);
  assert.match(head,/Тип<\/span><strong>/);
  assert.match(head,/Продажа/);
  assert.match(head,/Покупка/);
  assert.match(head,/Ранг<\/span><strong>\{fmt\(selectedOrder.rank\)\}/);
  assert.doesNotMatch(card,/Ранг \/ заряды|Тип объявления|selectedOrder.charges/);
  assert.match(styles,/\.overview-order-head-tag\{/);
});

test('The two editable values share a larger size and color; confirmation clears on edits',()=>{
  assert.match(styles,/\.overview-order-edit-metric input\{[^}]+color:#ffcf83;[^}]+34px/);
  assert.match(styles,/\.overview-order-edit-metric \.tenno-currency-icon-platinum\{width:27px/);
  assert.equal((card.match(/oninput=\{\(\)=>\{confirmed='';\}\}/g)||[]).length,2);
  assert.match(app,/action==='update' && !overviewOrderSaveReady/);
  assert.match(app,/Number\.isInteger\(Number\(platinum\)\)/);
  assert.match(app,/Number\.isInteger\(Number\(quantity\)\)/);
  assert.match(card,/orderAction\('close'\)/);
  assert.match(card,/orderAction\('delete'\)/);
});
