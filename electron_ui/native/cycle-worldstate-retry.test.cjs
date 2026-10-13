'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'../src/App.svelte'),'utf8');
test('cycle countdown only uses a future verified expiry',()=>{
  assert.match(src,/Number\(cycle\.expiry\)>clockNow/);
  assert.doesNotMatch(src,/if\(seconds<=0\)return 'обновление…'/);
});
test('worldstate request failure is shown locally and preserves last snapshot',()=>{
  const text=src.slice(src.indexOf('async function fetchWorld'),src.indexOf('async function copyReply'));
  assert.match(text,/worldError=http\?/);
  assert.match(text,/mergeWorldSnapshots\(world,incoming,clockNow\)/);
  assert.doesNotMatch(text,/notice\(e\.message,true\)/);
  assert.match(src,/class:cycle-warning=\{!!\(worldError\|\|worldStatus\(world,clockNow\)\)\}/);
});
test('manual and timed refresh share a nonoverlapping request',()=>{
  assert.match(src,/if\(worldRefreshing\)return null/);
  assert.match(src,/worldRefreshing=true/);
  assert.match(src,/finally\{worldRefreshing=false;\}/);
});
