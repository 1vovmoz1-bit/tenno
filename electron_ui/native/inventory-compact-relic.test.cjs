'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const ui=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
const css=fs.readFileSync(path.join(root,'src/theme.css'),'utf8');
const inventory=ui.slice(ui.indexOf("{:else if page==='Инвентарь'}"),ui.indexOf("{:else if page==='Мои ордера'}"));

test('manual price button removed; select queues refresh at priority',()=>{
  assert.doesNotMatch(inventory,/Проверить цену/);
  assert.match(ui,/queueInventoryPrices\(false,\[item.key\],true\)/);
  assert.match(inventory,/ux-inventory-price-note/);
});
test('market and sale controls stay in compact shared panel',()=>{
  assert.match(inventory,/ux-inventory-context-compact/);
  assert.match(inventory,/Выставить на продажу/);
  assert.match(inventory,/WF WIKI/);
  assert.match(css,/\.ux-inventory-context-compact \.ux-price-pair>div/);
});
test('doubleclick on relic loads verified contents in dialog',()=>{
  assert.match(inventory,/ondblclick=\{\(\)=>openItemCard\(row\)\}/);
  assert.match(ui,/window.tenno.call\('relic_contents',\{key:item.key\}\)/);
  assert.match(ui,/selected.category==='relics'/);
  assert.match(ui,/relicContents\.rewards/);
  assert.match(css,/tenno-relic-rewards/);
});
test('Russian mod descriptions only, gameplay art and 250 ms preserved',()=>{
  assert.match(ui,/modCardLines=\$derived\(descriptionLines\(selected, modDescriptionStatus\[selected\?\.key\]/);
  assert.match(ui,/use:fitModDescription=\{modCardVersion\}/);
  assert.match(ui,/class="tenno-mod-fusion"/);
  assert.match(css,/tenno-inventory-dialog-250/);
});
