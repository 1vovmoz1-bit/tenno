import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fissureArt, relicArt, runeArt} from './relic-art.mjs';
import {inventoryImageSource} from './inventory-display.mjs';

test('a relic, fissure and mod never share artwork, and grade does not change the relic',()=>{
  const icons = new Set();
  for (const tier of ['Лит','Мезо','Нео','Акси','Реквием','Омния']) {
    icons.add(fissureArt({tier}));
    if (tier !== 'Омния') icons.add(relicArt({name:tier}));
  }
  assert.equal(icons.size,11);
  assert.equal(relicArt({name:'Омния'}),'');
  assert.equal(fissureArt({tier:'Этерна'}),'');
  const prefix='/Lotus/Types/Game/Projections/T5VoidProjectionImmortal';
  for (const suffix of ['ABronze','BSilver','CGold','DPlatinum','OmniA']) {
    const src=inventoryImageSource({category:'relics',game_ref:prefix+suffix},()=>null);
    assert.equal(src,relicArt({name:suffix==='OmniA'?'Реквием Этерна':'Реквием I'}));
    icons.add(src);
  }
  for(const name of ['Лок','Ксета','Джаху','Воум','Риз','Фэз','Нетра','Кхра','Аул']){
    icons.add(runeArt({name}));
  }
  assert.equal(icons.size,21);
  assert.equal(runeArt({name:'Реквием II'}),'');
  assert.equal(inventoryImageSource({category:'relics',name:'Lith W3 Radiant'},()=>null),'./relic-art/lith.svg');
  for(const src of icons){
    assert.match(src,/^\.\/relic-art\/[a-z-]+\.svg$/);
    const svg=readFileSync(new URL('../public/'+src,import.meta.url),'utf8');
    assert.doesNotMatch(svg,/<script|<image|href=["'](?!#)/i);
  }
});
