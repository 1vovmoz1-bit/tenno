// Include the feature's offline planner contract in npm test / CHECK_WINDOWS.cmd.
import '../../tests/farm_routes/planner.test.mjs';
import '../../tests/farm_routes/preview-paths.test.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { farmWorldKey, planFarm } from './features/farm-routes/planner.mjs';

test('farm projection ignores reordered feeds, unrelated events and countdown text', () => {
  const cycles = [{key:'cetus', state:'День', expiry:180}, {key:'vallis', state:'Холод', expiry:120}];
  const fissures = [{identity:'a', tier:'Neo', node:'Mars', expiry:105.75}, {identity:'b', expiry:130}];
  const key = farmWorldKey({cycles, fissures}, 100);
  assert.equal(farmWorldKey({cycles:[...cycles].reverse().concat({key:'baro', expiry:190}),
    fissures:[fissures[1], {...fissures[0], subtitle:'1 сек.'}, {expiry:103}]}, 105.5), key);
  assert.notEqual(farmWorldKey({cycles, fissures}, 105.75), key);
  for (const change of [{tier:'Lith'}, {mission:'Захват'}, {is_hard:false}, {node:'Earth'}, {expiry:105.8}]) {
    assert.notEqual(farmWorldKey({cycles, fissures:[{...fissures[0], ...change}, fissures[1]]}, 100), key);
  }
  assert.notEqual(farmWorldKey({cycles:[{...cycles[0], state:'Ночь'}, cycles[1]], fissures}, 100), key);
});

test('open farm plan drops a fissure at its server deadline without another feed', () => {
  const event = {kind:'relic', chance:5, conditions:[], available:true, mission:'', expires:105.75};
  const data = {items:[{id:'part', name:'Деталь', owned:0, sources:[event]}]};
  const goals = [{id:'part',quantity:1}];
  assert.equal(planFarm(data, goals, 105.5).routes.length, 1);
  assert.equal(planFarm(data, goals, 105.75).routes.length, 0);
});
test('unverified opening is shown as a lead rather than a runnable mission', () => {
  const sources = [{kind:'relic', chance:50, conditions:[], available:null, mission:'', expires:null}];
  const item = {id:'part', name_ru:'Деталь', owned:null, sources};
  const {goals,routes} = planFarm({items:[item]}, [{id:'part',quantity:1}], 100);
  assert.equal(goals[0].missing, null);
  assert.equal(goals[0].sources.length, 1);
  assert.deepEqual(routes, []);
});
