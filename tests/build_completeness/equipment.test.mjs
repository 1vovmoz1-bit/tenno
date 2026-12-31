import test from 'node:test';
import assert from 'node:assert/strict';
import {cellStatus,formaPlan,unlockedRank} from '../../electron_ui/src/features/build-completeness/equipment.mjs';

test('fixed cells distinguish unknown, explicitly blank and untouched polarities',()=>{
  const slots=[
    {id:'',polarity:null},
    {id:'mod',polarity:null},
    {original:'none',polarity:null},
    {polarity:'none'},
    {original:'none',polarity:'none'},
    {original:'umbra',polarity:'umbra'},
    {original:'none',polarity:'universal'},
    {original:'madurai',polarity:'none'}
  ];
  assert.equal(cellStatus(undefined),'empty');
  assert.deepEqual(slots.map(cellStatus),['empty','unknown','unknown','unknown','match','match','change','change']);
  assert.deepEqual(formaPlan({slots}),{changes:2,unknown:3,total:null});
});

test('resolving the final unknown makes the Forma count and unlocked rank exact',()=>{
  const gear={setup:{forma:1},slots:[{original:'none',polarity:'umbra'},{id:'mod',polarity:'naramon'}]};
  const item={max_capacity:80};
  assert.deepEqual(formaPlan(gear),{changes:1,unknown:1,total:null});
  assert.equal(unlockedRank(gear,item),null);
  gear.slots[1].original='naramon';
  assert.deepEqual(formaPlan(gear),{changes:1,unknown:0,total:1});
  assert.equal(unlockedRank(gear,item),34);
});
