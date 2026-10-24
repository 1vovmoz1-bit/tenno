'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const base=path.resolve(__dirname,'..');
const script=pathToFileURL(path.join(base,'src/mod-description-fit.mjs')).href;
const ui=fs.readFileSync(path.join(base,'src/App.svelte'),'utf8');
const css=fs.readFileSync(path.join(base,'src/theme.css'),'utf8');
test('Russian mod effects use correct rank and keep all stat lines',async()=>{
  const {descriptionLines}=await import(script);
  const lines=descriptionLines({rank:1,stats:[['Сила 5%'],['Сила 10%','Время 8 с','Урон +7%','Дополнительный эффект']]});
  assert.deepEqual(lines,['Сила 10%','Время 8 с','Урон +7%','Дополнительный эффект']);
});
test('description normalization keeps Russian punctuation but removes technical newlines',async()=>{
  const {descriptionLines}=await import(script);
  assert.deepEqual(descriptionLines({description:'Сопротивление  +7,5%\\nВремя  15 с\nШанс: 10%'}),['Сопротивление +7,5%','Время 15 с','Шанс: 10%']);
  assert.deepEqual(descriptionLines({},'Загружаю русское описание…'),['Загружаю русское описание…']);
});
test('fit selects largest actually fitting size and keeps a minimum for scrolling',async()=>{
  const {selectDescriptionSize,FONT_STEPS}=await import(script);
  assert.equal(selectDescriptionSize(size=>size<=15),15);
  assert.equal(selectDescriptionSize(size=>size<=12.5),12.5);
  assert.equal(selectDescriptionSize(()=>false),11.5);
  assert.equal(FONT_STEPS[0],16);
  assert.equal(FONT_STEPS.at(-1),8.5);
  assert.equal(selectDescriptionSize(size=>size<=10.5),10.5);
  assert.equal(selectDescriptionSize(size=>size<=9),9);
  assert.equal(selectDescriptionSize(()=>false),8.5);
  assert.ok(FONT_STEPS.every((value,i)=>i===0||value<FONT_STEPS[i-1]));
});
test('Svelte attaches fit to the real mod card, not a separate preview',()=>{
  assert.match(ui,/import \{descriptionLines, fitModDescription\}/);
  assert.match(ui,/use:fitModDescription=\{modCardVersion\}/);
  assert.match(ui,/title=\{modCardDisplayLines\.join/);
  assert.match(css,/\.tenno-item-dialog \.tenno-mod-stats\{/);
  assert.match(css,/overflow-y:auto/);
});
