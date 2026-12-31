import test from 'node:test';
import assert from 'node:assert/strict';
import {standardRoi,asPercentFields,parsePercentFields,roiMode} from './relic-roi.mjs';
test('standard and custom ROI round-trip through Russian percent fields',()=>{
  for(const roi of [standardRoi,[.12,.41,.83,.51]])assert.deepEqual(parsePercentFields(asPercentFields(roi)).roi,roi);
  assert.deepEqual(parsePercentFields(['20,5','40','85.5','48']).roi,standardRoi);
});
test('unfinished, out-of-bounds, reversed and narrow drafts cannot be saved',()=>{
  for(const row of [['','40','85','48'],['20,','40','85','48'],['-1','40','85','48'],['20','40','101','48'],['75','40','30','48'],['20','40','85','41'],['20','40','24','48']])assert.ok(parsePercentFields(row).error);
});
test('only the persisted standard sentinel chooses automatic mode',()=>{
  assert.equal(roiMode(null),'unknown');
  assert.equal(roiMode([.2,.4,NaN,.5]),'unknown');
  assert.equal(roiMode([...standardRoi]),'auto');
  assert.equal(roiMode([.12,.41,.83,.51]),'manual');
});
