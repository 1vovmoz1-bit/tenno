'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const root=path.resolve(__dirname,'..');
const url=pathToFileURL(path.join(root,'src/mod-card-theme.mjs')).href;

test('rank zero is visually unfilled, not rank one',async()=>{
  const {modFusionPips}=await import(url);
  assert.deepEqual(modFusionPips({rank:0,fusion_limit:5}),[false,false,false,false,false]);
});
test('real fusion limit determines count and filled ranks',async()=>{
  const {modFusionPips}=await import(url);
  assert.deepEqual(modFusionPips({rank:3,fusion_limit:5}),[true,true,true,false,false]);
  assert.deepEqual(modFusionPips({rank:5,fusion_limit:5}),[true,true,true,true,true]);
  assert.equal(modFusionPips({rank:0,fusion_limit:10}).length,10);
});
test('unknown or contradictory metadata must never fabricate a rank bar',async()=>{
  const {modFusionPips}=await import(url);
  for (const value of [
    {rank:0},{rank:5,fusion_limit:null},{rank:6,fusion_limit:5},
    {rank:-1,fusion_limit:5},{rank:0,fusion_limit:0},
    {rank:0,fusion_limit:100},{rank:0,fusion_limit:'5'},
    {rank:null,fusion_limit:5}
  ]) assert.deepEqual(modFusionPips(value),[]);
});
test('mod rank markers only render from metadata, other inventory widgets stay intact',()=>{
  const app=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
  const bridge=fs.readFileSync(path.join(root,'..','electron_bridge.py'),'utf8');
  assert.match(app,/modCardFusion=\$derived\(modFusionPips\(selected\)\)/);
  assert.match(app,/\{#if modCardFusion.length\}/);
  assert.doesNotMatch(app,/Math\.max\(3,Number\(selected\.rank/);
  assert.match(bridge,/'fusion_limit': meta\.get\('fusionLimit'\)/);
});
