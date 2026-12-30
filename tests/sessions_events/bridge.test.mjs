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
  await assert.rejects(call('record_trade', {price:30}), /недоступна/);
  assert.deepEqual(calls, ['sessions_events']);
  const bridge = readFileSync(new URL('../../electron_bridge.py', import.meta.url), 'utf8');
  assert.match(bridge, /'sessions_events':\s*self\.sessions_events/);
});
