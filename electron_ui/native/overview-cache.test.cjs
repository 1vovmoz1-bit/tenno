'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..','..');
const source=fs.readFileSync(path.join(root,'electron_ui/src/App.svelte'),'utf8');
const html=fs.readFileSync(path.join(root,'electron_ui/index.html'),'utf8');
const main=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
test('overview shows cycles rather than retired quick actions and keeps manual world refresh',()=>{
  const overview=source.indexOf("{#if page==='Обзор'}");
  const inventory=source.indexOf("{:else if page==='Инвентарь'}");
  assert.ok(overview>=0 && inventory>overview);
  const region=source.slice(overview,inventory);
  assert.match(region,/Таймеры циклов планет/);
  assert.match(region,/onclick=\{\(\)=>fetchWorld\(\)\}/);
  assert.doesNotMatch(region,/Быстрые действия/);
  // Manual inventory sync in Overview was explicitly restored after this test was written.
  assert.match(region,/onclick=\{helperSync\}/);
  assert.doesNotMatch(source,/Импорт JSON|>Обновить WFM<|>Изображения WFCD</);
});
test('CDN icons are fetched through local image cache with explicit CSP',()=>{
  assert.match(source,/tenno-image:\/\/asset\/item\?key=/);
  assert.match(html,/img-src[^;]*tenno-image:/);
  assert.match(main,/registerSchemesAsPrivileged/);
  assert.match(main,/protocol\.handle\('tenno-image'/);
  assert.match(main,/app\.getPath\('userData'\)/);
});
test('WFM existing persistent authorization remains unchanged',()=>{
  const auth=require('./wfm-auth.cjs');
  assert.equal(auth.WFM_PARTITION,'persist:tenno-wfm-login');
});
