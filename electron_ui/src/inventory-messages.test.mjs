import test from 'node:test';
import assert from 'node:assert/strict';
import {inventoryEmptyText, orderSummary} from './inventory-messages.mjs';

test('inventory distinguishes absent, failed, empty and filtered snapshots', () => {
  const empty = {inventory_count:0, synced:'2026-12-30'};
  assert.match(inventoryEmptyText({}), /ещё не синхронизирован/);
  assert.match(inventoryEmptyText({},false,false,true), /Синхронизация не удалась/);
  assert.match(inventoryEmptyText(empty,false,true), /Не удалось загрузить/);
  assert.match(inventoryEmptyText(empty,true,true), /Читаю/);
  assert.match(inventoryEmptyText(empty), /Инвентарь пуст/);
  assert.match(inventoryEmptyText({cached_inventory:true}), /Инвентарь пуст/);
  assert.match(inventoryEmptyText({inventory_count:1},false,false,true), /фильтру/);
});

test('Russian order counts include teens and compound numerals', () => {
  for (const n of [1,21,101]) assert.equal(orderSummary(n), n+' ордер получен');
  for (const n of [2,4,22]) assert.equal(orderSummary(n), n+' ордера получено');
  for (const n of [0,5,11,12,14,111]) assert.equal(orderSummary(n), n+' ордеров получено');
  assert.equal(orderSummary(1,true), '1 ордер загружен');
});
