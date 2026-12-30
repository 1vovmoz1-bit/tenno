import test from 'node:test';
import assert from 'node:assert/strict';
import { goalFor, planFarm, searchItems } from '../../electron_ui/src/features/farm-routes/planner.mjs';

const farm = { location: 'Равнины', mission: 'zone:plains', kind: 'farm', mode: 'Рыбалка',
  chance: null, conditions: [], phase: '' };
const source = changes => ({ ...farm, ...changes });
const item = (id, changes = {}) => ({ id, name: id, aliases: [], sources: [farm], owned: 0, ...changes });
const target = (id, quantity = 1) => ({ id, quantity });
const plan = (items, now = 100) => planFarm({ items }, items.map(i => target(i.id)), now);

test('one trip may include ore and fish but cannot bridge day to night', () => {
  const { routes } = plan([item('ore'), item('day', { sources: [source({phase:'День'})] }),
    item('night', { sources: [source({phase:'Ночь'})] })]);
  assert.deepEqual(routes.map(r => r.entries.map(e => e.goal.id)), [['ore', 'day'], ['ore', 'night']]);
});

test('expired cycle becomes unknown; the former opposite phase no longer blocks planning', () => {
  const fish = item('fish', { sources: [source({ phase: 'Ночь', cycle: { state: 'День', expires: 200 } })] });
  assert.equal(plan([fish]).routes.length, 0);
  assert.equal(plan([fish], 200).routes[0].entries[0].source.available, null);
});

test('same mission preserves rotations and per-drop odds without inventing combined odds', () => {
  const a = source({mission:'node:test', rotation:'A', chance:0.5});
  const b = { ...a, rotation:'B', chance:8 };
  const { routes } = plan([item('first', {sources:[a]}), item('second', {sources:[b]}),
    item('unknown-node', {sources:[source({mission:''})]})]);
  assert.equal(routes.length, 2);
  assert.deepEqual(routes[0].entries.map(({source}) => [source.rotation, source.chance]), [['A', 0.5], ['B', 8]]);
  assert.equal(routes[0].chance, undefined);
});

test('one relic pick per opening, no empty stack or expired fissure', () => {
  const relic = source({kind:'relic', chance:2, expires:150});
  const items = [item('a', { sources:[relic] }), item('b', { sources:[relic] }),
    item('c', { sources:[{...relic, available:false}] }),
    item('d', { sources:[{...relic, hint:true}] })];
  assert.equal(plan(items).routes.length, 2);
  assert.equal(plan(items, 150).routes.length, 0);
});

test('purchases use known deficit only, respecting snapshot lifetime', () => {
  const price = { unit:5, stale:false, expires:250 };
  const part = item('part', {owned:4, price});
  assert.equal(goalFor(part, 7, 100).cost, 15);
  assert.equal(goalFor(part, 7, 250).cost, null);
  assert.equal(goalFor({...part, owned:null}, 7, 100).cost, null);
  assert.equal(goalFor({...part, owned:false}, 7, 100).missing, null);
  assert.equal(price.stale, false);
});

test('completed, missing and duplicate absolute targets do not create phantom stops', () => {
  const { goals, routes } = planFarm({items:[item('x',{owned:2})]},
    [target('x',10), target('x',2), target('lost'), target('bad', -1)]);
  assert.deepEqual(goals.map(g => g.missing), [0, null]);
  assert.equal(routes.length, 0);
  assert.equal(goals[1].name.includes('lost'), false);
});

test('independent craft goals share one stock while preserving explicit resource targets', () => {
  const recipe = { ingredients:[{id:'ore', quantity:4}], output:1 };
  const items = [item('a',{recipe, sources:[]}), item('b',{recipe, sources:[]}), item('ore',{owned:6})];
  const result = planFarm({items}, [target('a'), target('b'), target('ore', 2)]);
  assert.equal(result.ingredients[0].missing, 4);
  assert.equal(result.routes[0].entries.length, 1);
  assert.equal(result.routes[0].entries[0].goal.quantity, 10);
  assert.equal(items[2].owned, 6);
  assert.equal(plan([{...items[0], owned:null}, {...items[2], owned:12}]).ingredients.length, 0);
});

test('search by Russian, English, aliases and destination', () => {
  const items = [item('a',{name_ru:'Чертёж', name_en:'Blueprint', aliases:['ЛП']})];
  for (const q of ['чертеж', 'BLUEPRINT', 'лп Равнины']) assert.deepEqual(searchItems(items, q), items);
});
