'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {API,forwardApiCall}=require('./api-commands.cjs');
const root=path.resolve(__dirname,'../..');
const svelte=fs.readFileSync(path.join(root,'electron_ui/src/App.svelte'),'utf8');
const bridge=fs.readFileSync(path.join(root,'electron_bridge.py'),'utf8');
test('player-facing card keeps internal translation diagnostics out of the dialog',()=>{
  assert.doesNotMatch(svelte,/tenno-mod-log|modLogText|refreshModLog|copyModLog/);
  assert.match(svelte,/mod_localization_item/);
});
test('read-only log is allowed through both bridges',async()=>{
  assert.ok(API.has('mod_localization_log'));
  assert.match(bridge,/'mod_localization_log':self\.mod_localization_log/);
  const engine={request:async(command,args)=>({command,limit:args.limit})};
  assert.deepEqual(await forwardApiCall(engine,'mod_localization_log',{limit:70}),
    {ok:true,data:{command:'mod_localization_log',limit:70}});
});
