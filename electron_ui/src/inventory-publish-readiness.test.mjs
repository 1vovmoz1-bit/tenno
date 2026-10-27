import test from 'node:test';
import assert from 'node:assert/strict';
import {publishBlockReason,canPublishItem} from './inventory-publish-readiness.mjs';
import fs from 'node:fs';
const state={connected:true,verified:true,cached_inventory:false};
const item={slug:'jahuu',market_id:'verified-market-id',quantity:4,
  category:'requiem',charges:null,publish_eligible:true};
test('unknown charges warn but do not disable sale',()=>{
  assert.equal(publishBlockReason(item,state,8,1),'');
  assert.equal(canPublishItem(item,state,8,1),true);
});
test('read-only price refresh does not block, sync and publishing do',()=>{
  assert.equal(publishBlockReason(item,state,8,1,{busy:'Загрузка WFM',busyCommand:'price_urgent'}),'');
  assert.match(publishBlockReason(item,state,8,1,{busy:'Синхронизация',busyCommand:'sync_helper'}),/Заверши/);
  assert.match(publishBlockReason(item,state,8,1,{publishing:true}),/выполняется/);
});
test('exact market ID, stock and backend eligibility remain mandatory',()=>{
  assert.match(publishBlockReason({...item,market_id:''},state,8,1),/ID/);
  assert.match(publishBlockReason({...item,publish_eligible:false,publish_block_reason:'Нельзя обменять'},state,8,1),/Нельзя/);
  assert.match(publishBlockReason(item,state,8,5),/Количество/);
});
test('single batch charge warning and dedicated publish gate are wired to UI',()=>{
  const ui=fs.readFileSync(new URL('./App.svelte',import.meta.url),'utf8');
  assert.match(ui,/preparedKind==='requiem' && skipped\.some\(d=>String\(d\.reason\|\|''\)\.startsWith\('Заряды не удалось'\)/);
  assert.match(ui,/selected\.category==='requiem' && selected\.charges==null/);
  assert.match(ui,/publishing=true/);
  assert.match(ui,/inventoryPublishReason=\$derived\(publishBlockReason/);
  assert.doesNotMatch(ui,/12 раз|подтверди заряды каждого/);
});
