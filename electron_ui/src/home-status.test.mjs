import test from 'node:test';
import assert from 'node:assert/strict';
import {homeStep,homeQuoteLabel,homeOrdersText} from './home-status.mjs';
test('Home distinguishes startup failure, new profile, and confirmed empty inventory',()=>{
  assert.equal(homeStep({}).tone,'quiet');
  assert.equal(homeStep({},true).route,'journal');
  assert.equal(homeStep({synced:'',inventory_count:0,verified:false}).tone,'next');
  assert.equal(homeStep({synced:'2026-03-09 07:25 UTC',inventory_count:0,verified:true}).detail,'09.03.2026 · 07:25 UTC');
});
test('Home never presents the restored or partial snapshot as tradable; server block wins',()=>{
  assert.equal(homeStep({cached_inventory:true}).tone,'warn');
  assert.match(homeStep({inventory_count:3,verified:true,sell_block_reason:'Проверь время.'}).detail,/Проверь время/);
  assert.equal(homeStep({inventory_count:3,verified:false}).tone,'warn');
  assert.match(homeStep({cached_inventory:true,synced:'Неизвестно'}).detail,/Время снимка неизвестно/);
});
test('Unknown prices and proven zero are distinct; stale quotes are labelled',()=>{
  assert.match(homeQuoteLabel({priced:null},{}),/нет данных/);
  assert.match(homeQuoteLabel({priced:0},{staleItems:0,freshItems:0}),/Нет известных/);
  assert.match(homeQuoteLabel({priced:8},{staleItems:5,freshItems:3}),/устарело: 5/);
});

test('Order read failure is neither logout nor confirmed empty; retry is explicit',()=>{
  assert.match(homeOrdersText(true,false,'',false,true),/Не удалось/);
  assert.match(homeOrdersText(true,true,'',false,false),/пока нет/);
  assert.match(homeOrdersText(true,false,'cached',false,true),/не подтверждён/);
  assert.match(homeOrdersText(false,false,'',false,true),/после входа/);
});
