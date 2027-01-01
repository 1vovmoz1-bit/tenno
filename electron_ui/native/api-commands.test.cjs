'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {API,forwardApiCall}=require('./api-commands.cjs');
const ui=fs.readFileSync(path.resolve(__dirname,'../src/App.svelte'),'utf8');
const market=fs.readFileSync(path.resolve(__dirname,'../src/MarketTerminal.svelte'),'utf8');
const main=fs.readFileSync(path.resolve(__dirname,'main.cjs'),'utf8');
const bridge=fs.readFileSync(path.resolve(__dirname,'../../electron_bridge.py'),'utf8');

test('all Svelte API calls are allowed through Electron IPC',()=>{
  const invoked=new Set();
  for(const pattern of [/\bwindow\.tenno\.call\(['"]([^'"]+)['"]/g, /\brequest\(['"]([^'"]+)['"]/g]){
    for(const [,command] of ui.matchAll(pattern))invoked.add(command);
  }
  assert.ok(invoked.size>=20,`Unexpectedly few UI requests: ${invoked.size}`);
  assert.deepEqual([...invoked].filter(name=>!API.has(name)),[], 'Missing command in Electron allowlist');
});
test('new V4 endpoints are allowed by Electron and Python',()=>{
  for(const cmd of ['price_urgent','prices_start','order_market','mod_localization_item','mod_localization_start','mod_localization_log','relic_contents']){
    assert.ok(API.has(cmd),cmd+' missing from Electron API');
    assert.match(bridge,new RegExp(`['"]${cmd}['"]\\s*:`),cmd+' missing from Python dispatch');
  }
  assert.match(main,/const \{forwardApiCall\}=require\('\.\/api-commands\.cjs'\)/);
  assert.match(main,/ipcMain\.handle\('api-call',async\(_event,command,args\)=>\{/);
  assert.match(main,/await forwardApiCall\(engine,command,args\)/);
  assert.ok(!API.has('run arbitrary code'));
  assert.ok(!API.has('import_inventory')); // handled exclusively by file-dialog IPC
});

test('real IPC forwarder sends previously blocked requests to Python engine',async()=>{
  const calls=[];
  const engine={request:async(command,args,timeout)=>{
    calls.push({command,args,timeout});
    return {echo:command,accepted:args.key||args.id||null};
  }};
  for(const cmd of ['price_urgent','mod_localization_item','mod_localization_log','prices_start','order_market','relic_contents','mod_localization_start']){
    const args={key:'mod-key',id:'test-id'};
    assert.deepEqual(await forwardApiCall(engine,cmd,args),{ok:true,data:{echo:cmd,accepted:'mod-key'}});
  }
  assert.equal(calls.length,7);
  assert.ok(calls.every(x=>x.timeout===120000));
  assert.deepEqual(await forwardApiCall(engine,'run arbitrary code',{}),{ok:false,error:'Команда недоступна'});
  assert.equal(calls.length,7);
});

test('item database read-only command is on allowlist', async()=>{assert.ok(API.has('item_database'));const r=await forwardApiCall({request:async(c)=>({command:c})},'item_database',{});assert.equal(r.data.command,'item_database');});

test('terminal reads, preview and ticket confirmation are explicit; direct mutations stay closed', async()=>{
  for(const name of ['market_search','market_book','market_preview','market_confirm']){
    assert.ok(market.includes("call('"+name+"'"));
    assert.ok(bridge.includes("'"+name+"':"));
    const reply=await forwardApiCall({request:async(c,a)=>[c,a]},name,{item_id:'тест'});
    assert.deepEqual(reply,{ok:true,data:[name,{item_id:'тест'}]});
  }
  for(const name of ['order_update','order_close','order_delete','publish'])
    assert.equal(API.has(name),false);
});

test('planning integrations forward only their explicit commands and original arguments',async()=>{
  for (const command of ['farm_snapshot','collection_snapshot','relic_snapshot','craft_reserve_preview','craft_reserve_confirm']){
    const args={ticket:'подтверждение'};
    const result=await forwardApiCall({request:async(c,a)=>[c,a]},command,args);
    assert.deepEqual(result,{ok:true,data:[command,args]});
  }
  assert.equal(API.has('craft_reserve'),false);
});
test('Riven search is read-only and explicit',()=>assert.ok(API.has('riven_search') && !API.has('riven_bid')));
