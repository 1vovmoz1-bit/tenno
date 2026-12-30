import test from 'node:test';
import assert from 'node:assert/strict';
import {observe, readWatches, watchKey, chart} from './market-history.mjs';
import ipc from '../native/api-commands.cjs';

const item = {item_id:'mod', stale:false}, variant = {rank:0};
const rule = {key:watchKey('mod', variant), item_id:'mod', name:'Мод', variant, side:'ask', threshold:10, after:99000, hit:false};
const sample = (price, checked=100) => ({complete:true, item, variant,
  live:{checked, ttl:90, stale:false, ask:price, bid:price}});

test('inclusive thresholds, persisted latch, a fresh exit and re-entry for both sides', () => {
  for (const [side, outside, inside] of [['ask', 11, 9], ['bid', 9, 11]]) {
    const first = observe({...rule, side}, sample(10), 105000);
    assert.ok(first.notify);
    const [saved] = readWatches({getItem:() => JSON.stringify([first.watch])}, 'key');
    assert.equal(observe(saved, sample(outside), 105000), null);
    assert.equal(observe(saved, sample(inside, 101), 105000).notify, false);
    const exit = observe(saved, sample(outside, 102), 105000);
    assert.equal(exit.notify, false);
    assert.ok(observe(exit.watch, sample(10, 103), 105000).notify);
  }
});

test('missing, old, mismatched and stale prices cannot notify or rearm', () => {
  const snapshot = sample(10);
  for (const hit of [true, false]) {
    const watch = {...rule, hit};
    for (const s of [null, sample(9,99), sample(0), sample(9,106), sample(null), sample(NaN),
      {...snapshot, item:{...item, stale:true}}, {...snapshot, complete:false}, {...snapshot, variant:{}},
      {...snapshot, live:{...snapshot.live, stale:true}}, {...snapshot, item:{...item, item_id:'other'}}]) {
      assert.equal(observe(watch, s, 105000), null);
    }
    assert.equal(observe(watch, snapshot, 190000), null);
  }
});

test('UTC graph preserves vacant days and does not fabricate zeros', () => {
  const days = chart({expected:7, points:[{at:86400, median:4}, {at:3*86400, median:6}]}, 7*86400);
  assert.deepEqual(days.map(d => d.y), [72, null, 12, null, null, null, null]);
});

test('public history uses explicit IPC allowlist', async () => {
  const reply = await ipc.forwardApiCall({request:async command => command}, 'market_history', {});
  assert.deepEqual(reply, {ok:true, data:'market_history'});
});
