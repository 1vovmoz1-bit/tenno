'use strict';
const {test}=require('node:test');const assert=require('node:assert/strict');
const fs=require('node:fs');const path=require('node:path');
const ui=fs.readFileSync(path.join(__dirname,'../src/App.svelte'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'../src/theme.css'),'utf8');
const section=ui.slice(ui.indexOf("    {:else if page==='Мои ордера'}"),ui.indexOf("    {:else if page==='Аналитика'}"));
test('no 30-second order overlay, inquiries tab, BUY list or order panel scrolling',()=>{
 assert.doesNotMatch(ui,/name:'Торговые обращения'/);
 assert.doesNotMatch(section,/showGameInfo\(\{kind:'order'/);
 assert.doesNotMatch(section,/Покупают онлайн|price_guidance|orderDetailMode==='buy'/);
 assert.match(section,/orderMarket\.sell_orders\.slice\(0,3\)/);
 assert.match(section,/orderAction\('update'\)/);
 assert.match(css,/\.ux-order-market-context>\.ux-order-panel-animate\{overflow:hidden!important/);
});
test('inventory analytics and settings hotkey remain separate',()=>{
 assert.match(ui,/inventoryStats=payload\.valuation/); // full-snapshot aggregate, never a page slice
 assert.match(ui,/analyticsFocus==='inventory'/);
 assert.match(ui,/overlayHotkeySet\(value\)/);
 assert.match(ui,/showWorldOverlay\(\)/);
});
