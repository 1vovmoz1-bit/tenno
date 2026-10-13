'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {asciiJsonStringify}=require('./backend.cjs');

test('IPC request serialization is ASCII-only and restores all Cyrillic and emojis',()=>{
  const data={id:7,command:'world',args:{name:'Камбионский дрейф',state:'Ночь',emoji:'☀️',special:'\\"'}};
  const json=asciiJsonStringify(data);
  assert.match(json,/^[\x00-\x7F]*$/);
  assert.deepEqual(JSON.parse(json),data);
  assert.ok(json.includes('\\u041a'));
});

test('Overview never overwrites four UI location names with backend values',()=>{
  const src=fs.readFileSync(path.join(__dirname,'../src/App.svelte'),'utf8');
  const labels=fs.readFileSync(path.join(__dirname,'../src/worldstate-view.mjs'),'utf8');
  assert.match(src,/return \{\.\.\.location,\.\.\.cycle,name:location\.name,available/);
  for(const name of ['Земля','Цетус','Долина Сфер','Камбионский дрейф']){
    assert.ok(labels.includes(`name:'${name}'`));
  }
});
