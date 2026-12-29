import test from 'node:test';
import assert from 'node:assert/strict';
import { createCollectionAdapter } from '../../electron_ui/src/features/collection-crafting/adapter.mjs';

import { categoryName, collectionName, searchCollection } from '../../electron_ui/src/features/collection-crafting/labels.mjs';

const rows = [
  {id: 'item/1', kind: 'item', name: 'Форма', quantity: 1, mastery: {status: 'mastered'}},
  {id: 'item/2', kind: 'item', name: 'Форма', quantity: 0, mastery: {status: 'mastered', source: 'XPInfo'}},
  {id: 'bp/1', kind: 'blueprint', name: 'Форма', quantity: 2},
  {id: 'part/1', kind: 'component', name: 'Форма', quantity: null},
];
function newStorage() {
  const values = new Map();
  return {
    values,
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  };
}
const adapter = (storage, profile = 'a', readItems = async () => rows) =>
  createCollectionAdapter({readItems, storage, profile});

test('lazy read, unknown without evidence, manual mark persists by profile and ID across restarts', async () => {
  const storage = newStorage();
  const before = structuredClone(rows);
  let reads = 0;
  const first = adapter(storage, 'a', async () => { reads++; return rows; });
  assert.equal(reads, 0);
  const {items} = await first.load();
  assert.equal(items[0].mastery.status, 'unknown');
  assert.equal(items[1].mastery.source, 'XPInfo');
  assert.equal(items[3].quantity, null);
  first.setMastery('item/1', 'mastered');
  assert.equal(reads, 1);
  assert.deepEqual(rows, before);
  assert.deepEqual(JSON.parse([...storage.values.values()][0]), [['item/1', 'mastered']]);
  const second = adapter(storage, 'a', async () => [...rows].reverse());
  const loaded = await second.load();
  assert.deepEqual(loaded.items.at(-1).mastery, {status: 'mastered', source: 'manual'});
  assert.equal((await adapter(storage, 'b').load()).items[0].mastery.status, 'unknown');
  second.setMastery('item/1', null);
  assert.equal((await adapter(storage).load()).items[0].mastery.status, 'unknown');
});

test('an explicit manual override keeps XPInfo available and clearing restores it', async () => {
  const source = adapter(newStorage());
  await source.load();
  const changed = source.setMastery('item/2', 'unmastered').items[1];
  assert.deepEqual(changed.mastery, {status: 'unmastered', source: 'manual'});
  assert.equal(changed.xp, 'mastered');
  assert.deepEqual(source.setMastery('item/2', null).items[1].mastery, rows[1].mastery);
  for (const id of ['bp/1', 'part/1', 'missing']) assert.throws(() => source.setMastery(id, 'mastered'));
  assert.throws(() => source.setMastery('item/1', 'unknown'));
});

test('blocked, damaged or unscoped storage never silently accepts a mark or erases records', async () => {
  const damaged = {getItem: () => 'oops', setItem: assert.fail};
  for (const source of [adapter(damaged), adapter(null), adapter(newStorage(), '')]) {
    const {writable, items} = await source.load();
    assert.equal(writable, false);
    assert.equal(items[1].mastery.status, 'mastered');
    assert.throws(() => source.setMastery('item/1', 'mastered'));
  }
  const storage = newStorage();
  const source = adapter(storage);
  await source.load();
  storage.setItem = () => { throw new Error('full'); };
  assert.throws(() => source.setMastery('item/1', 'mastered'), /full/);
  assert.equal((await source.load()).items[0].mastery.status, 'unknown');
});

test('missing or duplicate stable IDs cannot assign a mark to another record', async () => {
  for (const invalid of [[rows[0], rows[0]], [{...rows[0], id: ''}]]) {
    await assert.rejects(adapter(newStorage(), 'a', async () => invalid).load());
  }
});

test('late read cannot replace the profile view used by a newer request', async () => {
  let finish;
  const stale = new Promise(resolve => { finish = resolve; });
  let first = true;
  const source = adapter(newStorage(), 'a', () => {
    if (!first) return [rows[1]];
    first = false;
    return stale;
  });
  const slow = source.load();
  await source.load();
  finish([rows[0]]);
  await assert.rejects(slow);
  assert.throws(() => source.setMastery('item/1', 'unmastered'));
  assert.equal(source.setMastery('item/2', 'mastered').items[0].id, 'item/2');
});

test('Russian card keeps source English and aliases searchable across manual marks', async () => {
  const row = { ...rows[0], name: 'Wukong Prime', name_ru: 'Вуконг Прайм',
    name_en: 'Wukong Prime', aliases: ['Обезьяна'], search_alias: 'Wukong P',
    search_aliases: ['Царь обезьян', 'Monkey King'] };
  const source = adapter(newStorage(), 'a', () => [row,
    { ...rows[1], name: 'Рино', name_en: 'Rhino' },
    { ...rows[2], name: undefined, name_ru: 'Чертёж Рино', name_en: 'Rhino Blueprint' }]);
  assert.equal(collectionName((await source.load()).items[0]), 'Вуконг Прайм');
  const {items} = source.setMastery(row.id, 'mastered');
  for (const q of ['WUKONG prime', 'вуКонг', 'царь обезьян', 'monkey king', 'обезьяна']) {
    assert.deepEqual(searchCollection(items, q).map(item => item.id), [row.id]);
  }
  assert.deepEqual(searchCollection(items, 'RHINO').map(item => item.id), [rows[1].id, rows[2].id]);
  assert.deepEqual(searchCollection(items, 'чертеЖ').map(item => item.id), [rows[2].id]);
  assert.equal(collectionName({ name: 'Norg', search_alias: 'Норг', category: 'Fish' }), 'Норг');
  assert.equal(collectionName({ name: 'Norg' }), 'Norg');
  assert.equal(collectionName({ name: '/Lotus/Preview/Part' }), 'Неизвестный предмет');
  assert.deepEqual(['Warframes', 'Recipes', 'Resources', 'Components', 'Детали', 'UnknownCategory']
    .map(categoryName), ['Варфреймы', 'Чертежи', 'Ресурсы', 'Компоненты', 'Детали', 'Другое']);
});
