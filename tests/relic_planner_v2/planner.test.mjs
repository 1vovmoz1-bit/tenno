import test from 'node:test';
import assert from 'node:assert/strict';
import {createRelicPlanner, matchesRelic, planRelics as planAt, relicName} from '../../electron_ui/src/features/relic-planner-v2/planner.mjs';
import {patchRelicPrice, relicFeed} from '../../electron_ui/src/features/relic-planner-v2/prices.mjs';

import {advise, chooseOption, filterStock, gradeEffect, groupStock, rewardFocus} from '../../electron_ui/src/features/relic-planner-v2/decisions.mjs';
import {selectedSource} from '../../electron_ui/src/features/relic-planner-v2/selected-source.mjs';

const now = 1_750_000_000;
const planRelics = (data, squad) => planAt(data, squad, now);

const states = ['Intact', 'Exceptional', 'Flawless', 'Radiant'];
const objectives = ['platinum', 'ducats', 'wanted'];
const values = {
  pearl: {platinum: 3, ducats: 100},
  clasp: {platinum: 28, ducats: 15},
  plate: {platinum: 12, ducats: 65},
  seal: {platinum: 2, ducats: 25},
  blank: {platinum: 0, ducats: 0},
};

function table(id, state, entries) {
  return {
    id, state, vaulted: false,
    rewards: entries.map(([id, chance]) => ({id, chance, name: id, ducats: values[id].ducats})),
  };
}

function snapshot() {
  return {
    inventory: [{id: 'Lith A1', state: 'Intact', quantity: 2}],
    traces: 0,
    prices: Object.fromEntries(Object.entries(values).map(([id, {platinum}]) =>
      [id, {platinum, source: 'offline fixture', checked: now, stale: false}])),
    wanted: ['pearl', 'seal'],
    tables: [
      table('Lith A1', 'Intact', [['pearl', 10], ['clasp', 30], ['blank', 60]]),
      table('Lith B2', 'Flawless', [['plate', 20], ['blank', 45], ['seal', 35]]),
      table('Lith C3', 'Exceptional', [['clasp', 55], ['pearl', 25], ['blank', 20]]),
      table('Lith D4', 'Radiant', [['plate', 40], ['seal', 10], ['blank', 50]]),
    ],
  };
}

function current(plan) {
  const option = plan.options.find(o => o.id === 'Lith A1' && o.from === 'Intact' && o.state === 'Intact');
  assert.ok(option, 'own Intact relic is available to open');
  return option;
}

function priceEvent(slug, sell, checked, revision = 1) {
  return {event:'relic_prices', relic_revision:revision, value:{slug, market:{sell,checked,status:'fresh'}}};
}

test('only the exact online variant can replace a dated sell, including confirmed no offers', () => {
  const data = {...snapshot(), revision:1, price_ttl:20};
  const event = priceEvent('pearl', 41, now + 1);
  const patch = e => patchRelicPrice(data, e, now + 2);
  for (const invalid of [{rank:0}, {charges:3}, {scope:'visible'}, {sell_per_trade:2}, {sell:-1},
    {status:'unavailable'}, {sell:NaN}, {checked:now - 1}, {checked:now + 5}, {checked:null}]) {
    assert.equal(patch({...event,value:{slug:'pearl',market:{...event.value.market,...invalid}}}),data);
  }
  for (const invalid of [priceEvent('other', 20, now), priceEvent('pearl', 20, now, 0),
    priceEvent('pearl', 20, now, 2), {event:'price',value:{key:'pearl',sell:10,price_checked:now + 1}}])
    assert.equal(patch(invalid),data);
  const exact = {event:'price', relic_slug:'pearl', relic_revision:1,
    value:{sell:13,price_checked:now + 1,price_scope:'online'}};
  assert.equal(patch(exact).prices.pearl.platinum,13);
  assert.equal(patch({...exact,value:{...exact.value,price_scope:'visible'}}),data);
  const updated = patch(event);
  assert.equal(updated.tables,data.tables);
  assert.equal(updated.prices.clasp,data.prices.clasp);
  assert.equal(updated.prices.pearl.platinum,41);
  assert.equal(patchRelicPrice(updated, exact, now + 2),updated);
  assert.equal(patchRelicPrice(updated, event, now + 2),updated);
  assert.equal(patch(priceEvent('pearl', null, now + 1)).prices.pearl.platinum,null);
  assert.equal(patchRelicPrice(data,event,now + 21).prices.pearl.stale,true);
});

test('a price tick only recomputes affected grades and options, with squad, TTL and revision invalidation', () => {
  const data = {...snapshot(), revision:1, price_ttl:20};
  data.inventory.push({id:'Lith B2',state:'Flawless',quantity:1});
  const updated = patchRelicPrice(data,priceEvent('pearl',50,now+1),now+1);
  for (const squad of [[],[{id:'Lith C3',state:'Exceptional'}]]) {
    const compute = createRelicPlanner();
    const first = compute(data, squad, now);
    const next = compute(updated, squad, now+1);
    assert.deepEqual(next,planAt(updated,squad,now+1));
    assert.notEqual(next.tables[0],first.tables[0]);
    assert.notEqual(next.tables[2],first.tables[2]);
    assert.equal(next.tables[1],first.tables[1]);
    assert.equal(next.options[4] === first.options[4],!squad.length);
    assert.equal(next.nextExpiry,now+20);
    const revised = compute({...updated,revision:2},squad,now+2);
    assert.notEqual(revised.tables[1],next.tables[1]);
    assert.deepEqual(compute({...updated,revision:2},squad,now+20),planAt(updated,squad,now+20));
  }
});

test('price events during a read survive delivery, no repeated reads until the revision changes', async () => {
  const calls = [], views = [];
  let resolve;
  const feed = relicFeed(args => new Promise(done => {calls.push(args); resolve = done;}), v => views.push(v), assert.fail);
  const read = feed.refresh();
  feed.receive(priceEvent('pearl', 20, now+1));
  resolve({...snapshot(), revision:1});
  await read;
  assert.equal(views.at(-1).prices.pearl.platinum,20);
  feed.receive(priceEvent('pearl', 21, now+2));
  feed.receive(priceEvent('pearl', 5, now));
  feed.receive(priceEvent('blank', 12, now+2, 0));
  assert.equal(views.at(-1).prices.pearl.platinum,21);
  assert.deepEqual(calls,[{}]);
  const check = feed.receive({event:'inventory_changed'});
  assert.deepEqual(calls[1],{known_revision:1});
  resolve({unchanged:true,revision:1});
  await check;
  assert.equal(views.length,2);
  const newer = feed.receive(priceEvent('pearl', 11, now+3, 2));
  resolve({...snapshot(),revision:2});
  await newer;
  assert.equal(views.at(-1).revision,2);
  assert.equal(views.at(-1).prices.pearl.platinum,11);
  const late = feed.refresh();
  feed.close();
  resolve({...snapshot(),revision:3});
  await late;
  assert.equal(views.length,3);
});

test('shared guide table change refreshes the projection once; unchanged revision does not', async () => {
  const calls = [], views = [];
  let resolve;
  const feed = relicFeed(args => new Promise(done => {calls.push(args); resolve = done;}), v => views.push(v), assert.fail);
  const first = feed.refresh();
  feed.receive({event:'relic_tables_changed',relic_revision:2});
  resolve({...snapshot(), revision:1});
  await Promise.resolve();
  assert.deepEqual(calls,[{},{}]);
  resolve({...snapshot(),revision:2});
  await first;
  feed.receive({event:'relic_tables_changed',relic_revision:2});
  assert.equal(views.at(-1).revision,2);
  assert.equal(calls.length,2);
  feed.close();
});

function close(actual, expected) {
  assert.ok(Number.isFinite(actual) && Math.abs(actual - expected) < 1e-8, `${actual} ≠ ${expected}`);
}

// Each leaf is one possible squad roll. Pick the best reward separately for each objective.
function enumerate(tables, data) {
  const result = {platinum: 0, ducats: 0, wanted: 0};
  function visit(index, probability, roll) {
    if (index === tables.length) {
      result.platinum += probability * Math.max(...roll.map(r => data.prices[r.id].platinum));
      result.ducats += probability * Math.max(...roll.map(r => r.ducats));
      result.wanted += probability * Number(roll.some(r => data.wanted.includes(r.id)));
      return;
    }
    for (const reward of tables[index].rewards) {
      visit(index + 1, probability * reward.chance / 100, [...roll, reward]);
    }
  }
  visit(0, 1, []);
  return result;
}

test('Russian relic and reward labels remain searchable by source English names and aliases', () => {
  const data = snapshot();
  Object.assign(data.tables[0], {name_ru: 'Реликвия Лит A1', name_en: 'Lith A1 Relic', aliases: ['Первая']});
  Object.assign(data.inventory[0], {aliases: ['Из инвентаря']});
  Object.assign(data.tables[0].rewards[0], {name_ru: 'Чертёж Формы', name_en: 'Forma Blueprint',
    aliases: ['Forma BP', 'Схема Формы']});
  data.tables[0].rewards[1] = {id: 'slot:secret:2', chance: 30, ducats: 15};
  const {table} = current(planRelics(data));
  assert.equal(table.name, 'Реликвия Лит A1');
  assert.equal(table.rewards[0].name, 'Чертёж Формы');
  assert.equal(table.rewards[0].name_en, 'Forma Blueprint');
  assert.equal(table.rewards[1].name, 'Неизвестная награда');
  for (const term of ['чертеж формы', 'FORMA BLUEPRINT', 'forma bp', 'схема формы', 'lith a1 relic',
    'Лит А1', 'первая', 'из инвентаря', 'intact', 'нетронутая']) {
    assert.ok(matchesRelic(table, term), term);
  }
  assert.ok(!matchesRelic(table, 'неподходящий предмет'));
});

test('ranking distinguishes missing, stale and unverified prices including squad rewards', () => {
  const data = snapshot();
  const squad = [{id: 'Lith B2', state: 'Flawless'}];
  data.prices.seal.stale = true;
  const plan = planRelics(data, squad);
  let row = current(plan);
  assert.deepEqual(row.priceWarnings, ['Есть устаревшие цены']);
  assert.ok(row.platinum > 0);
  assert.deepEqual(plan.rankings.platinum, []);
  delete data.prices.clasp;
  row = current(planRelics(data, squad));
  assert.equal(row.platinum, null);
  assert.deepEqual(row.priceWarnings, ['Цена неизвестна', 'Есть устаревшие цены']);
  data.tables[1].rewards = [{id: 'blank', chance: 100, ducats: 0}, {id: 'seal', chance: 0, ducats: 0}];
  data.prices.blank.checked = null;
  const {rankings} = planRelics(data, squad);
  assert.deepEqual(rankings.ducats[0].priceWarnings, ['Цена неизвестна', 'Актуальность неизвестна']);
  assert.deepEqual(rankings.platinum, []);
});

test('checked and TTL age fresh prices out of ranking even when the cache flag is absent or false', () => {
  for (const ttl of [1200, 60]) {
    const data = snapshot();
    if (ttl !== 1200) data.price_ttl = ttl;
    delete data.prices.clasp.stale;
    data.prices.clasp.checked -= 1;
    const expires = now + ttl - 1;
    const fresh = planAt(data, [], expires - .01);
    assert.equal(fresh.nextExpiry, expires);
    assert.equal(fresh.rankings.platinum.length, 1);
    assert.deepEqual(current(fresh).priceWarnings, []);
    const expired = planAt(data, [], expires);
    assert.equal(expired.nextExpiry, expires + 1);
    assert.deepEqual(expired.rankings.platinum, []);
    assert.deepEqual(current(expired).priceWarnings, ['Есть устаревшие цены']);
    assert.equal(current(expired).platinum, current(fresh).platinum);
    const allExpired = planAt(data, [], expires + 1);
    assert.equal(allExpired.nextExpiry, null);
    assert.equal(current(allExpired).table.rewards[0].quote.stale, true);
    assert.equal(allExpired.rankings.ducats.length, 1);
    assert.equal(allExpired.rankings.wanted.length, 1);
  }
});

test('future and unknown times invalidate only platinum, including ally offers', () => {
  const squad = [{id: 'Lith B2', state: 'Flawless'}];
  for (const checked of [null, 0, 'yesterday', NaN, now * 1000, now + .01]) {
    const data = snapshot();
    data.prices.seal.checked = checked;
    const plan = planRelics(data, squad);
    const option = current(plan);
    assert.deepEqual(option.priceWarnings, [checked === now + .01 ? 'Дата в будущем' : 'Актуальность неизвестна']);
    assert.deepEqual(plan.rankings.platinum, []);
    assert.equal(option.platinum, null);
    assert.equal(plan.allies[0].rewards[2].platinum, null);
    assert.ok(option.wanted > 0 && option.ducats > 0);
    assert.equal(planRelics(data).rankings.platinum.length, 1);
  }
});

test('invalid TTL and a future date flagged by the adapter never confirm a quote', () => {
  const data = snapshot();
  for (const ttl of [null, -1, 0, '60', Infinity]) {
    const row = current(planRelics({...data, price_ttl: ttl}));
    assert.equal(row.platinum, null);
    assert.deepEqual(row.priceWarnings, ['Актуальность неизвестна']);
  }
  data.prices.pearl.future = true;
  const row = current(planAt(data, [], now + 1));
  assert.equal(row.platinum, null);
  assert.deepEqual(row.priceWarnings, ['Дата в будущем']);
});

for (const size of [1, 2, 3, 4]) {
  test(`${size} player(s): each objective matches a complete enumeration of squad rolls`, () => {
    const data = snapshot();
    const tables = data.tables.slice(0, size);
    const squad = tables.slice(1).map(({id, state}) => ({id, state}));
    const before = structuredClone({data, squad});
    const plan = planRelics(data, squad);
    const actual = current(plan);
    const expected = enumerate(tables, data);
    for (const goal of objectives) {
      close(actual[goal], expected[goal]);
      assert.deepEqual(plan.rankings[goal].map(o => [o.id, o.state]), [['Lith A1', 'Intact']]);
    }
    assert.equal(actual.cost, 0);
    assert.equal(actual.quantity, 2);
    assert.deepEqual({data, squad}, before);
  });
}

test('four copies of a ten-percent drop give a 34.39% chance of at least one', () => {
  const data = snapshot();
  data.wanted = ['pearl'];
  const squad = Array.from({length: 3}, () => ({id: 'Lith A1', state: 'Intact'}));
  close(current(planRelics(data, squad)).wanted, 0.3439);
});

test('refinement only charges the difference for one opening and excludes unaffordable ranks', () => {
  const data = snapshot();
  const costs = [0, 25, 50, 100];
  data.tables = states.map(state => table('Lith A1', state, [['pearl', 100]]));
  for (const [start, from] of states.entries()) {
    data.inventory = [{id: 'Lith A1', state: from, quantity: 3}];
    for (const traces of [0, 24, 25, 49, 50, 74, 75, 99, 100]) {
      data.traces = traces;
      const {options, rankings} = planRelics(data);
      assert.deepEqual(options.map(o => o.state).sort(), states.slice(start).sort());
      const affordable = [];
      for (const o of options) {
        const cost = costs[states.indexOf(o.state)] - costs[start];
        assert.equal(o.from, from);
        assert.equal(o.cost, cost);
        assert.equal(o.quantity, 3);
        assert.equal(o.affordable, cost <= traces);
        if (cost <= traces) affordable.push(o.state);
      }
      for (const goal of objectives) {
        assert.deepEqual(rankings[goal].map(o => o.state).sort(), [...affordable].sort());
      }
    }
  }
});

test('platinum, ducats and wanted rankings are sorted independently', () => {
  const data = snapshot();
  data.wanted = ['pearl', 'seal', 'plate'];
  data.tables = [
    table('Lith A1', 'Intact', [['clasp', 100]]),
    table('Lith B2', 'Intact', [['pearl', 75], ['blank', 25]]),
    table('Lith C3', 'Intact', [['seal', 25], ['plate', 75]]),
  ];
  data.inventory = data.tables.map(({id, state}) => ({id, state, quantity: 1}));
  const {rankings} = planRelics(data);
  assert.deepEqual(rankings.platinum.map(o => o.id), ['Lith A1', 'Lith C3', 'Lith B2']);
  assert.deepEqual(rankings.ducats.map(o => o.id), ['Lith B2', 'Lith C3', 'Lith A1']);
  assert.deepEqual(rankings.wanted.map(o => o.id), ['Lith C3', 'Lith B2', 'Lith A1']);
});

test('missing reward values invalidate just the affected objective', () => {
  for (const missing of ['platinum', 'ducats']) {
    const data = snapshot();
    const expected = enumerate([data.tables[0]], data);
    if (missing === 'platinum') delete data.prices.pearl;
    else data.tables[0].rewards[0].ducats = null;
    const plan = planRelics(data);
    const option = current(plan);
    assert.equal(option[missing], null);
    assert.deepEqual(plan.rankings[missing], []);
    assert.ok(option.issues.length || plan.issues.length);
    for (const goal of objectives.filter(goal => goal !== missing)) {
      close(option[goal], expected[goal]);
      assert.equal(plan.rankings[goal].length, 1);
    }
  }
});

test('absent drop data never turns into a numeric recommendation', () => {
  for (const missing of ['own table', 'chances', 'squad table', 'owned refinement']) {
    const data = snapshot();
    const squad = missing === 'squad table' ? [{id: 'Lith X9', state: 'Radiant'}] : [];
    if (missing === 'own table') data.tables = [];
    if (missing === 'chances') {
      for (const reward of data.tables[0].rewards.slice(0, 2)) reward.chance = null;
    }
    if (missing === 'owned refinement') data.inventory[0].state = null;
    const plan = planRelics(data, squad);
    for (const goal of objectives) assert.deepEqual(plan.rankings[goal], []);
    assert.ok(plan.issues.length || plan.options.some(o => o.issues.length));
  }
});

test('known zero values remain valid rankings', () => {
  const data = snapshot();
  data.tables = [table('Lith A1', 'Intact', [['blank', 100]])];
  const plan = planRelics(data);
  for (const goal of objectives) {
    assert.equal(current(plan)[goal], 0);
    assert.equal(plan.rankings[goal].length, 1);
  }
});

test('unknown traces still allow opening a relic in its existing refinement', () => {
  const data = snapshot();
  data.traces = null;
  data.tables.push(table('Lith A1', 'Exceptional', [['pearl', 100]]));
  const plan = planRelics(data);
  assert.equal(current(plan).affordable, true);
  for (const goal of objectives) {
    assert.deepEqual(plan.rankings[goal].map(o => o.state), ['Intact']);
  }
});

test('Requiem Eterna has a single free option and independent squad rolls, with no upgrades', () => {
  const relic = {id: 'Requiem Eterna', state: 'Unrefinable'};
  const rewards = ['lohk', 'xata', 'jahu', 'vome', 'ris', 'fass', 'netra', 'khra']
    .map(id => ({id, chance: 12.5}));
  const data = {inventory: [{...relic, quantity: 3}], wanted: ['lohk'], tables: [{...relic, rewards}]};
  for (const traces of [null, 1000]) {
    const plan = planRelics({...data, traces}, [relic]);
    assert.equal(plan.options.length, 1);
    assert.equal(plan.options[0].cost, 0);
    assert.equal(plan.rankings.wanted[0].wanted, 1 - (7 / 8) ** 2);
    assert.ok(!plan.issues.some(note => note.includes('отголоск')));
    assert.equal(plan.tables[0].name, 'Реквием Этерна');
    assert.ok(matchesRelic(plan.tables[0], 'Этерна'));
    assert.ok(matchesRelic(plan.tables[0], 'Eterna'));
  }
  assert.equal(planRelics(data, [{...relic, state: 'Intact'}]).options.length, 0);
  assert.equal(planRelics(data, [{...relic, id: 'Lith A1'}]).options.length, 0);
});

test('legacy Requiem I–IV keep their own names and four refinements', () => {
  for (const code of ['I', 'II', 'III', 'IV']) {
    const id = 'Requiem ' + code;
    assert.equal(relicName({id}), 'Реквием ' + code);
    const plan = planRelics({inventory: [{id, state: 'Intact', quantity: 1}], traces: 100});
    assert.deepEqual(plan.options.map(o => o.state), states);
    assert.deepEqual(plan.options.map(o => o.cost), [0, 25, 50, 100]);
  }
});

test('vault status has no effect on a relic already owned', () => {
  const data = snapshot();
  const expected = enumerate([data.tables[0]], data);
  for (const vaulted of [true, false, null]) {
    data.tables[0].vaulted = vaulted;
    const actual = current(planRelics(data));
    assert.equal(actual.vaulted, vaulted);
    for (const goal of objectives) close(actual[goal], expected[goal]);
  }
});

test('quotes need provenance, invalid rolls never produce a partial ranking', () => {
  for (const patch of [{checked: 1_750_000_000_000}, {source: ' '}, {checked: null}, {platinum: -1}, {platinum: NaN}]) {
    const data = snapshot();
    Object.assign(data.prices.pearl, patch);
    const option = current(planRelics(data));
    assert.equal(option.platinum, null);
    close(option.wanted, .1);
    assert.ok(option.issues.length);
  }
  const data = snapshot();
  const extra = Array(4).fill({id: 'Lith A1', state: 'Intact'});
  for (const squad of [extra, Array(2), [null], [{id: 'Lith B2'}]]) {
    const plan = planRelics(data, squad);
    assert.ok(plan.issues.length);
    assert.deepEqual(plan.rankings.platinum, []);
  }
  data.tables[0].rewards[2].chance = 59.99;
  close(current(planRelics(data)).wanted, 10 / 99.99);
  data.tables[0].rewards[2].chance = 41;
  assert.equal(current(planRelics(data)).wanted, null);
});

test('unidentified rewards and conflicting tables cannot silently lower the odds', () => {
  const data = snapshot();
  data.tables[0].rewards[1].id = 'drop:unknown';
  const option = current(planRelics(data));
  assert.equal(option.wanted, null);
  assert.ok(option.ducats > 0);
  data.tables.push(data.tables[0]);
  assert.equal(current(planRelics(data)).ducats, null);
});

test('one squad opening never mixes Requiem with the four Omnia-compatible tiers', () => {
  const ordinary = {id:'Lith A1', state:'Intact'}, axi = {id:'Axi B2', state:'Intact'};
  const eterna = {id:'Requiem Eterna', state:'Unrefinable'}, legacy = {id:'Requiem IV', state:'Radiant'};
  const all = [ordinary, axi, eterna, legacy];
  const snapshot = {inventory:all.map(r => ({...r,quantity:1})), traces:100,
    tables:all.map(r => ({...r,rewards:[{id:'lohk',chance:100,name:'Лок'}]})), wanted:['lohk']};
  const ids = squad => [...new Set(planRelics(snapshot, squad).options.map(o => o.id))].sort();
  assert.deepEqual(ids([ordinary]), [axi.id,ordinary.id]);
  assert.deepEqual(ids([legacy]), [eterna.id,legacy.id]);
  const mixed = planRelics(snapshot,[ordinary,eterna]);
  assert.deepEqual(mixed.options, []);
  assert.equal(mixed.rankings.wanted.length,0);
  assert.match(mixed.issues.join(' '), /Реквием/);
  assert.equal(planRelics({...snapshot,inventory:[{...eterna,quantity:1}]},[ordinary]).options.length,0);
});

test('inventory groups do not count simulated upgrades as copies; allied holes keep owning selection and suppress advice', () => {
  const data=snapshot();
  data.inventory=[{id:'Lith A1',state:'Intact',quantity:2},{id:'Lith A1',state:'Radiant',quantity:3}];
  const solo=planRelics(data), broken=planRelics(data,[undefined]);
  const cards=groupStock(solo,broken,'platinum');
  assert.equal(cards.length,1); assert.equal(cards[0].quantity,5); assert.equal(cards[0].best,null);
  assert.equal(filterStock(cards,'Лит A1','all').length,1);
  const own=chooseOption(cards[0],'Intact','Radiant');
  assert.equal(own.quantity,2); assert.equal(own.cost,100);
  assert.equal(advise({row:own,goal:'platinum',complete:false,sameFamily:true,size:2}).title,'Укажи реликвии союзников');
});

test('missing and stale quotes never make a best opening or best-priced reward', () => {
  const data=snapshot();
  data.prices={};
  const solo=planRelics(data), card=groupStock(solo,solo,'platinum')[0];
  const row=chooseOption(card);
  assert.equal(card.best,null);
  assert.equal(rewardFocus(row.table,'platinum'),null);
  const answer=advise({row,scored:row,goal:'platinum',size:1,complete:true,sameFamily:true});
  assert.match(answer.why,/без свежих цен/);
  const unknown=planRelics({...data,tables:[]}).options[0];
  assert.match(advise({row:unknown,complete:true,sameFamily:true}).title,/Загрузи список/);
  for(const [id,p] of Object.entries(snapshot().prices)) data.prices[id]={...p,stale:true};
  const old=planRelics(data);
  assert.equal(groupStock(old,old,'platinum')[0].best,null);
  assert.equal(rewardFocus(old.options[0].table,'platinum'),null);
});

test('refinement example requires the same relic and exactly matched rewards', () => {
  const before={id:'Lith Z1',state:'Intact',rewards:[{id:'drop:part',name:'Деталь',chance:2}]};
  const after={...before,state:'Radiant',rewards:[{id:'drop:part',name:'Деталь',chance:10}]};
  assert.deepEqual(gradeEffect(before,after),{name:'Деталь',from:2,to:10,gain:8});
  assert.equal(gradeEffect(before,{...after,id:'Lith Z2'}),null);
  assert.equal(gradeEffect(before,{...after,rewards:after.rewards.concat(after.rewards)}),null);
});

test('explicit missing selection reads one WFCD table; rapid changes coalesce, prices require their own action', async () => {
  const reads=[],prices=[],states=[];
  let release;
  const source=selectedSource({async readTable(id){reads.push(id);if(reads.length===1) await new Promise(r=>release=r);},
    async readPrices(id){prices.push(id);},report:state=>states.push(state)});
  const first=source.select('Lith Z1','table');
  source.select('Lith Z1','table');source.select('Lith Z2','table');source.select('Axi A1','table');
  release();await first;
  assert.deepEqual(reads,['Lith Z1','Axi A1']); assert.deepEqual(prices,[]);
  assert.deepEqual(states.at(-1),{id:'Axi A1',busy:false,error:''});
  await source.select('Axi A1','prices');assert.deepEqual(prices,['Axi A1']);
  source.close();source.select('Lith Z3','table');assert.equal(reads.length,2);
});

import {masteryTargets,reason} from '../../electron_ui/src/features/relic-planner-v2/advice.mjs';
test('identical squad uses per-option independent rolls, one owner and one trace cost',()=>{
  const data={inventory:[{id:'Lith A1',state:'Intact',quantity:1}],traces:100,wanted:['pearl'],
    tables:[table('Lith A1','Radiant',[['pearl',10],['blank',90]])]};
  const run=createRelicPlanner();
  const nobody=[];
  for(const n of [1,2,3,4]){
    const best=run({...data,identical:n},nobody,now).rankings.wanted[0];
    assert.equal(best.cost,100);
    assert.ok(Math.abs(best.wanted-(1-.9**n))<1e-10);
    assert.ok(Math.abs(best.ducats-100*best.wanted)<1e-10);
  }
  assert.equal(run({...data,identical:4,traces:99},nobody,now).rankings.wanted.length,0);
});
test('mastery needs exact deficit and evidence, paused targets do not override wishes',()=>{
  const item={equipment:'w',owned:1,need:2,mastery:'unmastered',built:false,group:'wisp_prime_set'};
  const context={a:item,b:{...item,owned:2},c:{...item,built:true},d:{...item,owned:null},e:{...item,mastery:'unknown'}};
  assert.deepEqual(masteryTargets(context),['a']);
  assert.deepEqual(masteryTargets(context,new Map([['w','mastered']])),[]);
  const goals={order:['mastery','wisp'],masteryId:'w',paused:{}};
  assert.equal(reason('a',item,goals,[],new Map()),'Мастерство');
  goals.paused.mastery={};
  assert.equal(reason('a',item,goals,[],new Map()),'Висп');
  goals.paused.wisp={};
  assert.equal(reason('a',item,goals,['a'],new Map()),'Нужна');
});

test('a custom goal supersedes the default Wisp suggestion',()=>{
  const goals={order:['wisp'],targetId:'/Lotus/Weapon',quantity:2};
  const item={equipment:'/Lotus/Weapon',built:false,owned:0,need:1};
  assert.equal(reason('foo',item,goals,[],new Map()),'Цель');
  assert.equal(reason('foo',{...item,equipment:'else',group:'wisp_prime_set'},goals,[],new Map()),'');
  assert.equal(reason('foo',{ref:'/lotus/weapon',owned:1},goals,[],new Map()),'Цель');
  assert.equal(reason('foo',undefined,goals,[],new Map()),'');
});
