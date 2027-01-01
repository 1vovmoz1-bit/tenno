'use strict';
// Electron's renderer-to-Python allowlist. All new read-only bridge commands
// must be included here; the Python dispatcher validates them independently.
// Keep this explicit: never derive permissions from renderer-provided input.
const API=new Set([
  'status','inventory','catalog_sync','metadata_sync','sync_helper',
  'price','price_urgent','prices','prices_start','detail','inventory_market','order_market',
  'sessions_events','farm_snapshot','collection_snapshot','relic_snapshot','craft_reserve_preview','craft_reserve_confirm',
  'relic_contents','item_database','mod_localization_start','mod_localization_item','mod_localization_log',
  'build_snapshot','build_validate','build_catalog','goal_snapshot','goal_money',
  'orders','riven_search','market_search','market_history','market_book','market_preview','market_confirm',
  'plan','publish_prepared','stats','cost_set','market_week','world',
  'relic_notes','game_settings','riven_ocr','auto','wfm_status','relic_scan','relic_roi','relic_auto'
]);
async function forwardApiCall(engine,command,args){
  if(!API.has(command))return {ok:false,error:'Команда недоступна'};
  try{return {ok:true,data:await engine.request(command,args,command==='sync_helper'?180000:120000)};}
  catch(error){return {ok:false,error:error.message};}
}
module.exports={API,forwardApiCall};
