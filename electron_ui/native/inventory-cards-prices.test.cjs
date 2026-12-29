'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const ui=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
const css=fs.readFileSync(path.join(root,'src/theme.css'),'utf8');
const main=fs.readFileSync(path.join(root,'native/main.cjs'),'utf8');
const i=ui.slice(ui.indexOf("{:else if page==='Инвентарь'}"),ui.indexOf("{:else if page==='Мои ордера'}"));
test('inventory is a single card grid and no legacy tabs or table',()=>{
  assert.match(i,/ux-card-grid ux-inventory-only-cards/);
  assert.doesNotMatch(i,/Режимы инвентаря|ux-data-table|inventoryMode|\['list','Список'\]/);
});
test('single click selects, double click opens full mod-style card',()=>{
  assert.match(i,/onclick=\{\(\)=>focusItem\(row\)\}/);
  assert.match(i,/ondblclick=\{\(\)=>openItemCard\(row\)\}/);
  assert.match(ui,/class="tenno-mod-card"/);
  assert.match(css,/tenno-inventory-dialog-250/);
});
test('item detail has one unified price and sale section with wiki link',()=>{
  assert.match(i,/ux-inventory-sale-metrics ux-inventory-unified-metrics/);
  assert.match(i,/Выставить на продажу/);
  assert.match(i,/WF WIKI/);
  assert.doesNotMatch(i,/ux-tabs ux-tabs-context|itemMode==='overview'|itemMode==='market'/);
  assert.match(main,/parsed.hostname==='wiki\.warframe\.com'/);
});
test('price refresh is queued and cache is served to currently selected item',()=>{
  assert.match(ui,/prices_start/);
  assert.match(ui,/\$effect\(\(\)=>/);
  assert.match(ui,/if\(selected\?\.key===patch\.key\)\{selected=withQuote\(selected,patch\)/);
});

test('mod inventory thumbnails crop full card illustrations within existing viewport',()=>{
  assert.match(i,/class:ux-mod-thumb=\{isMod\(row\)\}/);
  assert.match(css,/\.ux-workspace \.ux-inventory-only-cards \.ux-mod-thumb img\s*\{[^}]*object-fit:cover;object-position:center 33%/);
  assert.match(css,/\.ux-workspace \.ux-inventory-only-cards \.ux-thumb\{width:100%;height:106px;overflow:hidden/);
  assert.match(css,/\.ux-workspace \.ux-inventory-only-cards \.ux-mod-thumb\{height:120px/);
  assert.doesNotMatch(css,/\.ux-workspace \.ux-inventory-only-cards \.ux-mod-thumb img\{object-fit:contain/);
});
