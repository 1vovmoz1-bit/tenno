// Include the feature's offline planner contract in npm test / CHECK_WINDOWS.cmd.
import '../../tests/farm_routes/planner.test.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { planFarm } from './features/farm-routes/planner.mjs';
test('unverified opening is shown as a lead rather than a runnable mission', () => {
  const sources = [{kind:'relic', chance:50, conditions:[], available:null, mission:'', expires:null}];
  const item = {id:'part', name_ru:'Деталь', owned:null, sources};
  const {goals,routes} = planFarm({items:[item]}, [{id:'part',quantity:1}], 100);
  assert.equal(goals[0].missing, null);
  assert.equal(goals[0].sources.length, 1);
  assert.deepEqual(routes, []);
});
