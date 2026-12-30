import test from 'node:test';
import assert from 'node:assert/strict';
import { evaluate } from '../../electron_ui/src/features/build-completeness/engine.mjs';

const stack = (rank, quantity = 1) => ({ rank, quantity });
const quote = (rank, platinum, at = 5000) => ({ rank, platinum, at, stale: false });
const frame = { kind: 'equipment', id: 'frame', stacks: [stack(null)], prices: [] };
const mod = (id, changes = {}) => ({
  kind: 'mod', id, name_en: 'Mod', max_rank: 10, base_drain: 4, rarity: 'rare',
  polarity: 'madurai', stacks: [stack(0)], prices: [], ...changes
});
const slot = (id, rank = 0, polarity = 'none') => ({ id, rank, polarity });
const group = (slots, capacity = 30) => ({ id: frame.id, capacity, slots });
const plan = (slots, items, capacity) => evaluate({ equipment: [group(slots, capacity)] },
  { items: [frame, ...items] }, 5000);

test('variant IDs are exact even with identical names, higher ranks cannot be downgraded', () => {
  const result = plan([slot('base', 2), slot('primed'), slot('absent'), slot('')], [
    mod('base', { stacks: [stack(3)] }), mod('primed')
  ]);
  assert.deepEqual(result.equipment[0].slots.map(s => s.status), ['missing', 'ready', 'unknown', 'empty']);
  assert.deepEqual(result.needs, { frame: 1, primed: 1 });
  assert.deepEqual(result.missing, [{ id: 'base', quantity: 1 }]);
  assert.equal(result.platinum, null);
});

test('one inventory across all equipment, exact before upgrades, no mutation or quantity expansion', () => {
  const build = { equipment: [group([slot('m', 9), slot('m', 3)]), group([slot('m', 2), slot('m', 3)])] };
  const snapshot = { items: [frame, mod('m', { stacks: [stack(2), stack(1, 2)] })] };
  const before = structuredClone(snapshot);
  const result = evaluate(build, snapshot);
  assert.deepEqual(result.equipment.map(e => e.status), ['ready', 'missing']);
  assert.deepEqual(result.equipment.flatMap(e => e.slots.map(s => [s.status, s.ownedRank])),
    [['missing', null], ['upgrade', 1], ['ready', 2], ['upgrade', 1]]);
  assert.deepEqual(result.needs, { frame: 1, m: 3 });
  assert.deepEqual(snapshot, before);
  assert.deepEqual(evaluate(build, snapshot), result);
});

test('unknown inventory and unranked copies are distinct, only confirmed ranks enter reserves', () => {
  const result = plan([slot('a'), slot('b'), slot('b'), slot('b'), slot('c', 11)], [
    mod('a', { stacks: null }), mod('b', { stacks: [stack(null), stack(0)] }), mod('c')
  ]);
  assert.deepEqual(result.equipment[0].slots.map(s => s.status), ['unknown', 'ready', 'unknown', 'missing', 'unknown']);
  assert.deepEqual(result.needs, { frame: 1, b: 1 });
  assert.deepEqual(result.missing, [{ id: 'b', quantity: 1 }]);
  assert.equal(result.endo, null);
});

test('exhausting a partial inventory does not quote or create a farm deficit', () => {
  const build = {equipment: [group([slot('m')]), group([slot('m')])]};
  const items = [{...frame, stacks_complete: false, prices: [quote(null, 30)]},
    mod('m', {stacks_complete: false, prices: [quote(0, 7)]})];
  const partial = evaluate(build, {items}, 5000);
  assert.deepEqual(partial.equipment.map(e => [e.status, e.slots[0].status]),
    [['ready', 'ready'], ['unknown', 'unknown']]);
  assert.deepEqual(partial.missing, []);
  assert.deepEqual(partial.needs, {frame: 1, m: 1});
  assert.equal(partial.platinum, null);
  assert.equal(partial.equipment[1].slots[0].purchaseRank, null);
  const complete = evaluate(build, {items: items.map(i => ({...i, stacks_complete: true}))}, 5000);
  assert.deepEqual(complete.missing, [{id: 'frame', quantity: 1}, {id: 'm', quantity: 1}]);
  assert.equal(complete.platinum, 37);
});

test('fusion charges only remaining steps and keeps unknown rarity unknown', () => {
  const result = plan([slot('a', 10), slot('b', 3), slot('c', 1), slot('d', 1)], [
    mod('a', { rarity: 'legendary' }), mod('b', { stacks: [stack(1)] }),
    mod('c', { rarity: 'uncommon' }), mod('d', { rarity: 'common' })
  ]);
  assert.deepEqual(result.equipment[0].slots.map(s => [s.endo, s.credits]),
    [[40920, 1976436], [180, 8694], [20, 966], [10, 483]]);
  assert.equal(result.endo, 41130);
  assert.equal(result.credits, 1986579);
  assert.equal(result.platinum, 0);
  const unknown = plan([slot('m', 1)], [mod('m', { rarity: null, name_en: 'Primed Something' })]);
  assert.equal(unknown.endo, null);
  assert.equal(unknown.credits, null);
});

test('prefer prices at the required rank, include a lower-rank purchase and equipment once', () => {
  const missingFrame = { ...frame, stacks: [], prices: [quote(null, 22)] };
  const result = evaluate({ equipment: [group([slot('m', 1), slot('m', 3)])] }, {
    items: [missingFrame, mod('m', { stacks: [], prices: [quote(0, 3), quote(1, 9), quote(4, 10)] })]
  }, 5000);
  assert.deepEqual(result.missing, [{ id: 'frame', quantity: 1 }, { id: 'm', quantity: 2 }]);
  assert.deepEqual(result.needs, {});
  assert.deepEqual(result.equipment[0].slots.map(s => s.purchaseRank), [1, 1]);
  assert.equal(result.platinum, 40);
  assert.equal(result.endo, 180);
  assert.equal(result.credits, 8694);
});

test('stale flags, exact expiry, future timestamps and unknown price ranks cannot reduce total cost', () => {
  const build = { equipment: [group([slot('m', 2)])] };
  const snapshot = { price_ttl: 10, items: [frame, mod('m', {
    stacks: [], prices: [quote(null, 1), quote(2, 20, 5001), { ...quote(2, 4), stale: true }, quote(0, 8, 4990)]
  })] };
  assert.equal(evaluate(build, snapshot, 4999).platinum, 8);
  const result = evaluate(build, snapshot, 5000);
  assert.equal(result.platinum, null);
  assert.equal(result.equipment[0].slots[0].stale, true);
  assert.equal(result.endo, null);
});

test('fixed ordinary slots use target ranks and the largest independent Forma savings first', () => {
  const slots = [slot('a', 5, 'madurai'), slot('b', 2), slot('c', 10, 'vazarin'), slot('')];
  const items = [mod('a'), mod('b'), mod('c')];
  const row = plan(slots, items, 18).equipment[0];
  assert.deepEqual(row.slots.map(s => s.drain), [5, 6, 18, 0]);
  assert.equal(row.drain, 29);
  assert.equal(row.forma, 1);
  assert.equal(plan(slots, items, 17).equipment[0].forma, 2);
  assert.equal(plan(slots, items, 14).equipment[0].forma, null);
  assert.equal(plan(slots, items, 29).equipment[0].forma, 0);
});

test('no ordinary Forma discount for Umbra, unknown polarities, special slots or incomplete metadata', () => {
  const umbra = mod('u', { polarity: 'umbra' });
  assert.equal(plan([slot('u', 6)], [umbra], 5).equipment[0].forma, null);
  assert.equal(plan([slot('u', 6, 'umbra')], [umbra], 5).equipment[0].drain, 5);
  for (const result of [
    plan([], []), plan([slot('')], []), plan([slot('m', 0, null)], [mod('m')]),
    plan([slot('m')], [mod('m', { type: 'Aura' })]), plan([slot('m')], [mod('m', { base_drain: null })])
  ]) {
    assert.equal(result.equipment[0].drain, null);
    assert.equal(result.equipment[0].forma, null);
  }
  const unknown = plan([slot('m')], [mod('m')], null).equipment[0];
  assert.equal(unknown.forma, null);
  assert.equal(unknown.drain, null);
});

test('rank zero needs no fusion even when no purchase quote is available', () => {
  const result = plan([slot('m', 0)], [mod('m', {stacks:[]})]);
  assert.deepEqual([result.platinum, result.endo, result.credits], [null, 0, 0]);
});
