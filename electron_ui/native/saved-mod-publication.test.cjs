'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');

const root=path.resolve(__dirname,'..');
const app=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
const bridge=fs.readFileSync(path.join(root,'..','electron_bridge.py'),'utf8');
const css=fs.readFileSync(path.join(root,'src/theme.css'),'utf8');

test('saved mod stock and unknown tradability are not disabled by permissions',()=>{
  assert.match(app,/state\.cached_inventory && \(\['mods','requiem'\]\.includes\(selected\?\.category\) \|\| confirmCachedStock\)/);
  assert.match(app,/selected\.tradable!=null \|\| \['mods','requiem'\]\.includes\(selected\?\.category\) \|\| allowUnverified/);
  assert.match(app,/selected\.tradable!==false/);
  assert.match(app,/!!selected\.market_id/);
  assert.match(app,/Number\(quantity\)<=Number\(selected\.quantity\)/);
});

test('the global permission banner is gone; non-mod options live inside card',()=>{
  assert.doesNotMatch(app,/aria-label="Разрешения на публикацию"/);
  assert.match(app,/aria-label="Подтверждение для других предметов"/);
  assert.match(app,/!\['mods','requiem'\]\.includes\(selected\?\.category\)/);
  assert.match(app,/confirmCachedStock/);
  assert.match(app,/allowUnverified/);
});

test('stale-mod notice is temporary, dismissible, and never submits an order',()=>{
  assert.match(app,/setTimeout\(\(\)=>\{stockToast=false;stockToastTimer=null;\},8000\)/);
  assert.match(app,/remindStockFromSnapshot\(\)/);
  assert.match(app,/{#if stockToast}/);
  assert.match(app,/onclick=\{dismissStockToast\}/);
  assert.match(app,/role="status" aria-live="polite"/);
  assert.match(css,/\.tenno-stock-toast\{/);
  const start=app.indexOf('function remindStockFromSnapshot()');
  const end=app.indexOf('\n  }',start);
  assert.doesNotMatch(app.slice(start,end),/window\.tenno|request\(|publish_batch/);
});

test('backend waives only single-mod stock toggle and keeps non-mod checks',()=>{
  assert.match(bridge,/item_category\(it\) in \('mods', 'requiem'\)/);
  assert.match(bridge,/not saved_mod and args\.get\('stock_confirmed'\) is not True/);
  assert.match(bridge,/draft = make_draft\(it,/);
  assert.match(bridge,/result = publish_batch\(self\.trade,\[draft\]/);
  assert.match(bridge,/if not self\.trade\.connected/);
  assert.match(bridge,/if not snapshot or not \(snapshot\.verified_for_trading or self\._restored_inventory\)/);
});
