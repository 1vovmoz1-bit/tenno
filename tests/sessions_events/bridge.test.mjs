import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ipc from '../../electron_ui/native/api-commands.cjs';
import {call} from '../../electron_ui/src/features/planning-bridge.mjs';

test('session commands use the planner bridge and Electron allowlist', async t => {
  const calls = [];
  const engine = {request: async (name, args) => { calls.push(name); return args; }};
  globalThis.window = {tenno: {call: (name, args) => ipc.forwardApiCall(engine, name, args)}};
  t.after(() => { delete globalThis.window; });
  const action = {action: 'loot', id: 'test', value: 90};
  assert.deepEqual(await call('sessions_events', action), action);
  const attribution = {action: 'attribute', id: 'test', event_id: 'reward', sale_id: 'exchange', revision: 3, origin: 'loot', quantity: 1};
  assert.deepEqual(await call('sessions_events', attribution), attribution);
  const page = {action: 'journal_page', id: 'test', offset: 10, pending_offset: 0};
  assert.deepEqual(await call('sessions_events', page), page);
  await assert.rejects(call('record_trade', {price:30}), /недоступна/);
  assert.deepEqual(calls, ['sessions_events', 'sessions_events', 'sessions_events']);
  const bridge = readFileSync(new URL('../../electron_bridge.py', import.meta.url), 'utf8');
  assert.match(bridge, /'sessions_events':\s*self\.sessions_events/);
});
