'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {API,forwardApiCall}=require('./api-commands.cjs');
const root=path.resolve(__dirname,'../..');
const svelte=fs.readFileSync(path.join(root,'electron_ui/src/App.svelte'),'utf8');
const bridge=fs.readFileSync(path.join(root,'electron_bridge.py'),'utf8');
test('translation log opens inside mod card with refresh and copy',()=>{
  assert.match(svelte,/details class="tenno-mod-log"/);
  assert.match(svelte,/isMod\(selected\)/);
  assert.match(svelte,/onclick=\{refreshModLog\}/);
  assert.match(svelte,/onclick=\{copyModLog\}/);
  assert.match(svelte,/navigator\.clipboard\.writeText\(modLogText\)/);
});
test('read-only log is allowed through both bridges',async()=>{
  assert.ok(API.has('mod_localization_log'));
  assert.match(bridge,/'mod_localization_log':self\.mod_localization_log/);
  const engine={request:async(command,args)=>({command,limit:args.limit})};
  assert.deepEqual(await forwardApiCall(engine,'mod_localization_log',{limit:70}),
    {ok:true,data:{command:'mod_localization_log',limit:70}});
});
