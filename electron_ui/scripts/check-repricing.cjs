'use strict';
// Run with Electron after vite build. Real renderer/preload, local IPC fixtures, no WFM session.
const {app, BrowserWindow, ipcMain, session} = require('electron');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const {setTimeout: wait} = require('node:timers/promises');

app.setPath('userData', fs.mkdtempSync(path.join(os.tmpdir(), 'tenno-finance-')));
const state = {connected: true, username: 'test_account'};
const item = {id: 'mine', itemId: 'part', display_name: 'Деталь Прайм', type: 'sell',
  market_slug: 'prime_part', quantity: 6, perTrade: 2, platinum: 66, visible: true};
const personal = {revenue: 90, expenses: 33, cash_flow: 57, realized_profit: 28, cost_of_sales: 22,
  known_sales: 1, unknown_sales: 1, sales_count: 2, purchases_count: 1, purchases: [],
  sales: [{name: 'Деталь Прайм', count: 1, known_sales: 1, cost_of_sales: 22, realized_profit: 28},
    {name: 'Усиление', count: 1, known_sales: 0, cost_of_sales: null, realized_profit: null}]};
const writes = [];
const statsCalls = [];
const history=Array.from({length:6},(_,i)=>({event:'game_trade',direction:'sell',
  when:new Date(Date.now()-(i+1)*3600000).toISOString(),
  name:'Fixture trade '+(i+1),price:5+i}));
let unexpected;
ipcMain.handle('health', () => ({}));
ipcMain.handle('ocr-hotkey-get', () => ({ok:true,active:true,hotkey:'Control+Shift+R'}));
ipcMain.handle('api-call', (_, command, args) => {
  let data;
  try {
    if (command === 'status') { assert.deepEqual(args, {}); data = state; }
    else if (command === 'game_settings') { assert.deepEqual(args, {}); data = {linked:false,missions:true,advice:true}; }
    else if (command === 'world') { assert.deepEqual(args, {}); data = {cycles:[],fissures:[]}; }
    else if (command === 'inventory') {
      assert.deepEqual(args, {summary_only:true,valuation_only:true});
      data = {valuation:{totalItems:0,totalUnits:0,pricedItems:0,unpricedItems:0,value:0,top:[],byCategory:[],
        freshItems:0,staleItems:0,coverage:null,oldestPrice:null,newestPrice:null,freshMinutes:30,nextChange:null},
        state:{inventory_count:0,verified:false,cached_inventory:false}};
    }
    else if (command === 'stats') {
      const expected = [
        {period:'30d',offset:0,limit:4,page_only:false},
        {period:'30d',offset:4,limit:4,page_only:true},
        {period:'30d',offset:0,limit:4,page_only:true}
      ];
      assert.deepEqual(args,expected[statsCalls.length]);
      statsCalls.push(args);
      data = {history:history.slice(args.offset,args.offset+args.limit),history_total:history.length,offset:args.offset};
      if (!args.page_only) data.personal=personal;
    }
    // Торговля opens the public market first; give that landing screen its own empty catalog.
    else if (command === 'market_search') {
      assert.deepEqual(args,{query:'',category:'all',offset:0,limit:32,force:false});
      data = {items: [], categories: [], total: 0, offset: 0, stale: false};
    }
    else if (command === 'orders') { assert.deepEqual(args, {}); data={orders:[item],state}; }
    else if (command === 'order_market') {
      assert.deepEqual(args,{id:'mine'}); data={sell_orders:[],buy_orders:[]};
    }
    else if (command === 'market_preview') {
      assert.deepEqual(args, {action: 'reprice', id: 'mine'});
      data = {ticket: 'review', summary: item.display_name, advice: {side: 'sell', old_price: 66,
        proposed_price: 40, threshold: 36, expected: 40, quantity: 6, per_trade: 2,
        reason: 'Учтены три предложения', eligible: true, median: 18, coverage: 5, liquidity: 4}};
    }
    else if (command === 'market_confirm') {
      assert.deepEqual(args,{ticket:'review',confirmed:true});
      assert.equal(writes.length,0);
      writes.push(args); item.platinum=40; data={orders:[item],state};
    }
    else throw Error('Unexpected request: '+command);
  } catch (error) {
    unexpected={command,args}; throw error;
  }
  return {ok: true, data};
});

async function check(width, height) {
  item.platinum = 66;
  writes.length = 0;
  statsCalls.length = 0;
  const win = new BrowserWindow({width, height, useContentSize: true, frame: false, show: false,
    webPreferences: {preload: path.resolve(__dirname, '../native/preload.cjs'), backgroundThrottling: false}});
  const js = code => win.webContents.executeJavaScript(code);
  const until = async code => {
    for (let i = 0; i < 120; i++) {
      if (await js(code)) return;
      await wait(50);
    }
    assert.fail('Renderer timeout: ' + code);
  };
  const click = async (selector, label = '') => until(`(() => {
    const node = [...document.querySelectorAll('${selector}')].find(el =>
      el.offsetWidth && !el.disabled && el.textContent.includes('${label}'));
    if (!node) return false;
    node.click();
    return true;
  })()`);
  await win.loadFile(path.resolve(__dirname, '../dist/index.html'));
  await until("document.querySelector('.tt-account-status.online') && !document.querySelector('.tt-notice')");
  await click('button[data-section="trade"]');
  await click('button[data-route="orders"]');
  await click('.ux-selectable-order-row');
  await click('button.reprice');
  await until("document.querySelector('dialog.order-review[open]')?.innerText.includes('120 пл.')");
  assert.equal(await js(`(() => {
    const dialog = document.querySelector('dialog.order-review');
    const rect = dialog.querySelector('.ux-gold-button').getBoundingClientRect();
    return rect.bottom <= innerHeight && rect.right <= innerWidth && dialog.scrollWidth <= dialog.clientWidth;
  })()`), true);
  await click('.order-review button', 'Отмена');
  assert.equal(writes.length, 0);
  await click('button.reprice');
  await click('.order-review button', 'Подтвердить цену');
  await until("document.querySelector('.tenno-order-compact-edit input')?.value === '40'");
  assert.deepEqual(writes, [{ticket: 'review', confirmed: true}]);
  await click('button[data-section="analytics"]');
  await click('button[data-route="deals"]');
  // The aggregate is fetched once; page changes exchange only bounded history rows.
  const pageMatches=(range,rows)=>`(()=>{
    const recent=document.querySelector('.ux-summary-recent');
    return recent && recent.querySelector('small')?.textContent.endsWith('6') &&
      recent.querySelector('nav')?.textContent.includes(${JSON.stringify(range)}) &&
      JSON.stringify([...recent.querySelectorAll(':scope > div > strong')].map(e=>e.textContent))===
        JSON.stringify(${JSON.stringify(rows.map(n=>'Продажа · Fixture trade '+n))});
  })()`;
  await until(pageMatches('1–4',[1,2,3,4]));
  await until("document.querySelector('.ux-summary-recent nav button:first-child')?.disabled");
  await click('.ux-summary-recent nav button','Старше');
  await until(pageMatches('5–6',[5,6]));
  await until("document.querySelector('.ux-summary-recent nav button:last-child')?.disabled");
  assert.equal(await js("document.querySelector('.ux-analytics-stats')?.textContent.includes('28')"),true);
  await click('.ux-summary-recent nav button','Новее');
  await until(pageMatches('1–4',[1,2,3,4]));
  assert.equal(statsCalls.length,3);
  await click('.ux-analytics-layout .ux-tabs button', 'Прибыль');
  await until("document.querySelector('.tt-journal-table')?.innerText.includes('28')");
  assert.equal(await js(`(() => {
    const table = document.querySelector('.tt-journal-table');
    return table.rows[2].cells[3].innerText.trim() === '—' && table.offsetWidth <= table.parentElement.clientWidth;
  })()`), true);
  assert.equal(unexpected,undefined);
  console.log('Repricing and finance passed in Electron', process.versions.electron, process.platform, width, height);
  win.destroy();
}
app.on('window-all-closed', () => {});
app.whenReady().then(async () => {
  session.defaultSession.webRequest.onBeforeRequest({urls:['http://*/*','https://*/*']},(_,done)=>done({cancel:true}));
  await check(1080, 680);
  await check(1480, 890);
  app.exit(0);
}).catch(error => { console.error(error); app.exit(1); });
