'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const ui=fs.readFileSync(path.resolve(__dirname,'../src/App.svelte'),'utf8');
test('double-click requests dedicated Russian description and urgent price',()=>{
  assert.match(ui,/window\.tenno\.call\('mod_localization_item',\{key\}\)/);
  assert.match(ui,/window\.tenno\.call\('price_urgent',\{key:item\.key,quote_only:true\}\)/);
});
test('description loading terminates even if API has no Russian translation',()=>{
  assert.match(ui,/modDescriptionStatus\[selected\?\.key\]/);
  const helper=fs.readFileSync(path.resolve(__dirname,'../src/mod-description-fit.mjs'),'utf8');
  assert.match(helper,/Русского описания для этого мода пока нет/);
  assert.match(ui,/if\(x\.event==='mod_ru_item'/);
});
test('missing market data and request failures are explained, not endless loading',()=>{
  assert.match(ui,/Нет товара WFM/);
  assert.match(ui,/У предмета нет точного соответствия WFM/);
  assert.match(ui,/if\(x\.event==='price_failed'/);
});
