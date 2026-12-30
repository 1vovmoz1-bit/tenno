import test from 'node:test';
import assert from 'node:assert/strict';
import { describeSlot } from '../../electron_ui/src/features/build-completeness/details.mjs';
import { evaluate } from '../../electron_ui/src/features/build-completeness/engine.mjs';

const stack = (rank, quantity = 1) => ({ rank, quantity });
const mod = { id: 'm', kind: 'mod', name_en: 'Mod', max_rank: 5, base_drain: 4, polarity: 'madurai', prices: [] };
const slot = { id: 'm', rank: 3, polarity: 'madurai' };

function details(stacks, slots = [slot]) {
  const item = { ...mod, stacks };
  const variant = { ...mod, id: 'primed', stacks: [stack(3)] };
  const build = { equipment: [{ id: '', capacity: 30, slots }] };
  const rows = evaluate(build, { items: [item, variant] }).equipment[0].slots;
  return slots.map((s, i) => describeSlot(item, s, rows[i]));
}

test('only the exact variant counts, even when names match', () => {
  assert.deepEqual(details([])[0], {
    stock: 'Нет', reason: 'Нет этой версии в инвентаре', base: 7, effective: 4
  });
  assert.deepEqual(describeSlot({ ...mod, id: 'primed', stacks: [stack(3)] }, slot, { status: 'unknown' }),
    { stock: 'Неизвестно', reason: 'Нет данных о моде', base: null, effective: null });
});

test('stock includes all copies, drain uses target rank and the engine result', () => {
  const rows = details([stack(1), stack(3), stack(5, 2)], [slot, { ...slot, polarity: null }, slot]);
  assert.deepEqual(rows, [
    { stock: '4 шт.', reason: 'Ранг совпадает', base: 7, effective: 4 },
    { stock: '4 шт.', reason: 'Нужно повысить ранг', base: 7, effective: null },
    { stock: '4 шт.', reason: 'Подходящие копии уже в билде', base: 7, effective: 4 }
  ]);
  assert.deepEqual(details([stack(3, 0), stack(4)])[0],
    { stock: '1 шт.', reason: 'Ранг выше цели. Снизить нельзя', base: 7, effective: 4 });
});

test('unknown inventory, unknown rank and empty slot remain distinct', () => {
  assert.deepEqual(details(null)[0],
    { stock: 'Неизвестно', reason: 'Нет данных об инвентаре', base: 7, effective: 4 });
  const rows = details([stack(null)], [slot, slot, { id: '', rank: 0 }]);
  assert.deepEqual(rows[0], { stock: '1 шт.', reason: 'Ранг копии неизвестен', base: 7, effective: 4 });
  assert.equal(rows[1].reason, 'Нет свободной подходящей копии');
  assert.deepEqual(rows[2], { stock: 'Нет', reason: 'Пустой слот', base: null, effective: 0 });
});

test('partial stock is a lower bound, not an exact quantity or a known rank problem', () => {
  const item = { ...mod, stacks: [stack(3)], stacks_complete: false };
  assert.deepEqual(describeSlot(item, slot, {status: 'ready'}),
    {stock: 'Не менее 1 шт.', reason: 'Ранг совпадает', base: 7, effective: null});
  const detail = describeSlot(item, slot, {status: 'unknown'});
  assert.equal(detail.stock, 'Не менее 1 шт.');
  assert.match(detail.reason, /Неполный снимок/);
  assert.equal(describeSlot({...item, stacks: []}, slot, {status: 'unknown'}).stock, 'Неизвестно');
});
