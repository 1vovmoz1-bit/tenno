'use strict';
// Electron's renderer-to-Python allowlist. All new read-only bridge commands
// must be included here; the Python dispatcher validates them independently.
// Keep this explicit: never derive permissions from renderer-provided input.
const API=new Set([
  'status','inventory','catalog_sync','metadata_sync','sync_helper',
  'price','price_urgent','prices','prices_start','detail','order_market','inventory_market',
  'relic_contents','item_database','mod_localization_start','mod_localization_item','mod_localization_log',
  'orders','order_update','order_close','order_delete','publish',
  'plan','publish_prepared','stats','cost_set','market_week','world',
  'auto','wfm_status','relic_scan','relic_roi','relic_auto'
]);
async function forwardApiCall(engine,command,args){
  if(!API.has(command))return {ok:false,error:'Команда недоступна'};
  try{return {ok:true,data:await engine.request(command,args,command==='sync_helper'?180000:120000)};}
  catch(error){return {ok:false,error:error.message};}
}
module.exports={API,forwardApiCall};
