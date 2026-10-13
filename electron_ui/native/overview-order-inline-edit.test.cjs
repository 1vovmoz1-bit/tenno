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

test('Overview order keeps the price and editor on one card, with no detail/edit tabs',()=>{
  assert.ok(start>=0&&end>start);
  assert.doesNotMatch(card,/overview-order-tabs|overviewOrderMode|Редактировать ордер →/);
  assert.match(card,/class="overview-order-price"/);
  assert.match(card,/class="overview-order-fields"[^>]*>/);
  assert.match(card,/bind:value=\{platinum\}/);
  assert.match(card,/bind:value=\{quantity\}/);
  assert.match(card,/onclick=\{\(\)=>orderAction\('update'\)\}/);
  assert.match(card,/disabled=\{!!busy\|\|!overviewOrderSaveReady\}/);
  assert.match(card,/Подтвердить сохранение/);
  assert.doesNotMatch(app,/overviewOrderMode/);
});

test('Overview price is horizontal and large, secondary properties subdued, confirmation resets on edits',()=>{
  assert.match(styles,/\.overview-order-metrics \.plat-inline\{display:inline-flex;align-items:center/);
  assert.match(styles,/\.overview-order-metrics \.plat-inline>span\{display:inline/);
  assert.match(styles,/\.overview-order-metrics strong\.overview-order-price\{font-size:30px/);
  assert.match(styles,/\.overview-order-info strong\{font-size:11px/);
  assert.equal((card.match(/oninput=\{\(\)=>\{confirmed='';\}\}/g)||[]).length,2);
  assert.match(app,/Number\.isInteger\(Number\(platinum\)\)/);
  assert.match(app,/Number\.isInteger\(Number\(quantity\)\)/);
  assert.match(card,/orderAction\('close'\)/);
  assert.match(card,/orderAction\('delete'\)/);
});
