'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const app=fs.readFileSync(path.join(root,'src','App.svelte'),'utf8');
const styles=fs.readFileSync(path.join(root,'src','theme.css'),'utf8');
const {API}=require('./api-commands.cjs');
const overview=app.slice(app.indexOf('class="command-secondary-column"'),app.indexOf("{:else if page==='Инвентарь'}"));
const inventory=app.slice(app.indexOf("{#if route==='items'}"),app.indexOf("{#if page==='Обзор'}",app.indexOf('class="tt-header-actions"')));
test('Overview offers inventory sync at bottom-right, regardless of cycle panel or open order',()=>{
  assert.match(overview, /\{#if overviewOrderOpen && selectedOrder\}/);
  const cycleSection=overview.slice(overview.indexOf('<section class="command-panel cycles-preview"'),overview.indexOf('</section>',overview.indexOf('<section class="command-panel cycles-preview"')));
  assert.match(cycleSection, /class="cycle-panel-actions"/);
  assert.match(cycleSection, /class="overview-sync-button" onclick=\{helperSync\}/);
  const orderSection=overview.slice(overview.indexOf('<section class="command-panel overview-order-panel'),overview.indexOf('</section>',overview.indexOf('<section class="command-panel overview-order-panel')));
  assert.match(orderSection, /class="overview-sync-actions"><button class="overview-sync-button" onclick=\{helperSync\}/);
  assert.match(styles,/\.cycles-preview \.cycle-panel-actions\{display:flex;justify-content:flex-end/);
});
test('Inventory toolbar offers the same existing sync action',()=>{
  assert.match(inventory, /<div class="tt-header-actions">[\s\S]*?onclick=\{helperSync\} disabled=\{!!busy\}/);
  const sync=app.slice(app.indexOf('async function helperSync()'),app.indexOf('function focusItem('));
  assert.match(sync,/const result\s*=\s*await request\('sync_helper'/);
  assert.match(sync,/applyInventory\(result\)/);
  assert.ok(API.has('sync_helper'));
});
test('Cycle cards never claim a countdown when current state is unknown',()=>{
  assert.match(app,/cycle\.state!=='Нет данных'/);
  assert.match(overview,/cycle\.available\?cycleRemaining\(cycle\.expiry\):'—'/);
});
