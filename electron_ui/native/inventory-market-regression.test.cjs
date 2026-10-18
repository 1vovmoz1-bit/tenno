'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {API,forwardApiCall}=require('./api-commands.cjs');
const fs=require('node:fs');
const path=require('node:path');

test('renderer allowlist passes inventory_market into Python',async()=>{
  assert.ok(API.has('inventory_market'));
  const mock={request:async(command,args)=>({command,args})};
  const response=await forwardApiCall(mock,'inventory_market',{key:'owned_mod'});
  assert.equal(response.ok,true);
  assert.equal(response.data.command,'inventory_market');
  assert.equal(response.data.args.key,'owned_mod');
  assert.equal((await forwardApiCall(mock,'arbitrary_command',{})).ok,false);
});

test('trade and synchronization API commands remain available',()=>{
  for(const command of ['publish','sync_helper','orders','order_update','price_urgent'])
    assert.ok(API.has(command),command);
});

test('mod text sanitizer hides WFCD DT placeholder but keeps readable Russian',async()=>{
  const file=fs.readFileSync(path.join(__dirname,'../src/mod-card-theme.mjs'),'utf8');
  const script=await import('data:text/javascript;charset=utf-8,'+encodeURIComponent(file));
  assert.equal(script.sanitizeModCardText('+15% урона <DT_FIRE_COLOR>огнем'),'+15% урона огнем');
  assert.equal(script.sanitizeModCardText('+15% к силе способностей'),'+15% к силе способностей');
});

test('sidebar compact mode retains links and market rows',()=>{
  const component=fs.readFileSync(path.join(__dirname,'../src/WfmQuickQuotes.svelte'),'utf8');
  const app=fs.readFileSync(path.join(__dirname,'../src/App.svelte'),'utf8');
  assert.match(component,/class:compact/);
  assert.match(component,/\.slice\(0,3\)/);
  assert.match(component,/itemUrl/);
  assert.match(app,/<WfmQuickQuotes compact market=\{inventoryMarket\}/);
});
