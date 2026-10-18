'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {API,forwardApiCall}=require('./api-commands.cjs');
const ui=fs.readFileSync(path.resolve(__dirname,'../src/App.svelte'),'utf8');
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
  for(const cmd of ['price_urgent','prices_start','order_market','inventory_market','mod_localization_item','mod_localization_start','mod_localization_log','relic_contents']){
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
  for(const cmd of ['price_urgent','mod_localization_item','mod_localization_log','prices_start','order_market','inventory_market','relic_contents','mod_localization_start']){
    const args={key:'mod-key',id:'test-id'};
    assert.deepEqual(await forwardApiCall(engine,cmd,args),{ok:true,data:{echo:cmd,accepted:'mod-key'}});
  }
  assert.equal(calls.length,8);
  assert.ok(calls.every(x=>x.timeout===120000));
  assert.deepEqual(await forwardApiCall(engine,'run arbitrary code',{}),{ok:false,error:'Команда недоступна'});
  assert.equal(calls.length,8);
});

test('item database read-only command is on allowlist', async()=>{assert.ok(API.has('item_database'));const r=await forwardApiCall({request:async(c)=>({command:c})},'item_database',{});assert.equal(r.data.command,'item_database');});

test('inventory mod effect hides WFCD formatting tokens',async()=>{
  const {sanitizeModCardLines}=await import('../src/mod-card-theme.mjs');
  const localized=['+15% урона <DT_FIRE_COLOR>огнем'];
  assert.deepEqual(sanitizeModCardLines(localized),['+15% урона огнем']);
  assert.match(ui,/ux-inventory-mod-effect" title=\{modCardDisplayLines\.join/);
  assert.doesNotMatch(ui,/ux-inventory-mod-effect" title=\{modCardLines\.join/);
});

test('windowed inventory uses compact WFM side-by-side offers without nested scroll',()=>{
  const wfm=fs.readFileSync(path.resolve(__dirname,'../src/WfmQuickQuotes.svelte'),'utf8');
  const css=fs.readFileSync(path.resolve(__dirname,'../src/inventory-story.css'),'utf8');
  assert.match(wfm,/wfm-quick-columns\{display:grid;grid-template-columns:repeat\(2,minmax\(0,1fr\)\)/);
  assert.match(wfm,/\.slice\(0,3\)/);
  assert.match(css,/\.ux-inventory-context-compact\{\s*max-height:none;overflow:visible/);
  assert.match(css,/\.ux-inventory-sale-actions\{\s*position:static/);
});
