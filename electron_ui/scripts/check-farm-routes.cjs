'use strict';
// Exercise the production bundle through the actual preload and nav in CI.
// A temporary profile + cached guide fixtures, no account, game or network.
const {app, BrowserWindow, ipcMain, session} = require('electron');
const {setTimeout: wait} = require('node:timers/promises');
const {execFileSync} = require('node:child_process');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tenno-farm-'));
const root = path.resolve(__dirname, '../..');
app.setPath('userData', dir);
const payload = JSON.parse(execFileSync(process.env.TENNO_CHECK_PYTHON || 'python',
  ['-X','utf8','tests/farm_routes/fixture.py'], {cwd:root,encoding:'utf8',
    env:{...process.env,PYTHONPATH:root,LOCALAPPDATA:dir}})).data;
const text = JSON.stringify(payload);
const split = Math.floor(text.length/2);
for (const channel of ['health','overlay-hotkey-get','desk-hotkey-get','guide-hotkey-get'])
  ipcMain.handle(channel, ()=>({}));
let unexpected;
ipcMain.handle('api-call', (_, command, args)=>{
  let data;
  if (command==='status') data={connected:false};
  else if (command==='world') data={cycles:[],fissures:[]};
  else if (command==='inventory') {
    // App's existing inventory pager requests a summary at startup / page changes,
    // even outside the Inventory page. This is not a request from FarmScreen.
    const expected={category:'all',keyword:'',sort:'name',page:0,page_size:100,summary_only:true};
    try { assert.deepEqual(args,expected); }
    catch (error) { unexpected={command,args}; throw error; }
    data={items:[],total:0,priced:0,page:0,page_size:100,
      valuation:{totalItems:0,totalUnits:0,pricedItems:0,unpricedItems:0,value:0,top:[],byCategory:[]},
      state:{inventory_count:0,verified:false,cached_inventory:false}};
  }
  else if (command==='farm_snapshot') data=args.cursor ? {text:text.slice(split),cursor:null} : {text:text.slice(0,split),cursor:'next'};
  else {unexpected=command; throw Error('Unexpected request: '+command);}
  return {ok:true,data};
});
async function check(width,height) {
  const win = new BrowserWindow({width,height,useContentSize:true,frame:false,show:false,
    webPreferences:{preload:path.resolve(__dirname,'../native/preload.cjs'),backgroundThrottling:false}});
  const js=code=>win.webContents.executeJavaScript(code);
  const until=async code=>{for(let i=0;i<120;i++){if(await js(code))return;await wait(50);}assert.fail('Timeout: '+code);};
  const click=async (selector,label)=>until(`(()=>{const el=[...document.querySelectorAll(${JSON.stringify(selector)})].find(e=>e.offsetWidth&&!e.disabled&&e.textContent.includes(${JSON.stringify(label)}));if(!el)return false;el.click();return true;})()`);
  const query=async value=>js(`(()=>{const input=document.querySelector('.farm-host input[type=search]');input.value=${JSON.stringify(value)};input.dispatchEvent(new Event('input',{bubbles:true}));})()`);
  await win.loadFile(path.resolve(__dirname,'../dist/index.html'));
  await click('nav button','Реликвии и события');
  await click('.pagehead button','Маршруты фарма');
  await until("document.querySelector('.farm-host input[type=search]')");
  for(const [term,title] of [['Азурит','Азурит'],['Pyrol','Пирол']]){
    await query(term);
    await until(`document.querySelector('.farm-host .item-title h2')?.textContent.includes(${JSON.stringify(title)})`);
    await js("(()=>{const field=document.querySelector('#farm-quantity');field.value='10';field.dispatchEvent(new Event('input',{bubbles:true}));})()");
    await click('.focus button','Добавить цель');
  }
  await until("document.querySelector('.farm-host .joint')?.textContent.includes('Общая миссия')");
  await click('.methods button','Покупка');
  await until("document.querySelector('.farm-host .comparison')?.textContent.includes('Нет данных о цене покупки')");
  assert.equal(await js(`[...document.querySelectorAll('.farm-host .panes,.farm-host .catalog,.farm-host .focus,.farm-host .schedule')].every(e=>e.clientWidth>0&&e.scrollWidth<=e.clientWidth+1&&e.getBoundingClientRect().right<=innerWidth+1)`),true);
  await click('.pagehead button','События и OCR');
  await click('.pagehead button','Маршруты фарма');
  await until("document.querySelectorAll('.farm-host .goal-list .choose').length===2");
  await js("localStorage.removeItem('tenno.farm.targets.v1')");
  assert.equal(unexpected,undefined);
  console.log('Farm navigation, RU/EN, shared route, no price, persistence & bounds:',width,height);
  win.destroy();
}
app.on('window-all-closed',()=>{});
app.whenReady().then(async()=>{
  session.defaultSession.webRequest.onBeforeRequest({urls:['http://*/*','https://*/*']},(_,done)=>done({cancel:true}));
  await check(1080,680); await check(1480,890); app.exit(0);
}).catch(err=>{console.error(err);app.exit(1);});
