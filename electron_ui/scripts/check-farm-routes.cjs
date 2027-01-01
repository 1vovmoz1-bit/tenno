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

// A hidden native window can return the previous compositor frame on Windows.
const capture = !!process.env.TENNO_CHECK_FARM_SHOTS;
if (capture) app.disableHardwareAcceleration();
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tenno-farm-'));
const root = path.resolve(__dirname, '../..');
app.setPath('userData', dir);
const payload = JSON.parse(execFileSync(process.env.TENNO_CHECK_PYTHON || 'python',
  ['-X','utf8','tests/farm_routes/fixture.py'], {cwd:root,encoding:'utf8',
    env:{...process.env,PYTHONPATH:root,LOCALAPPDATA:dir}})).data;
const text = JSON.stringify(payload);
const split = Math.floor(text.length/2);
ipcMain.handle('health', ()=>({}));
ipcMain.handle('ocr-hotkey-get', ()=>({ok:true,active:true,hotkey:'Control+Shift+R'}));
let unexpected, relicLanding=false, routeRequests=0;
ipcMain.handle('api-call', (_, command, args)=>{
  let data;
  if (command==='status') data={connected:false};
  else if (command==='game_settings') { assert.deepEqual(args,{}); data={linked:false,missions:true,advice:true}; }
  else if (command==='world') data={cycles:[],fissures:[]};
  else if (command==='inventory') {
    // Only the compact portfolio aggregate is expected outside Inventory.
    // FarmScreen must never request inventory pages or all item rows.
    const expected={summary_only:true,valuation_only:true};
    try { assert.deepEqual(args,expected); }
    catch (error) { unexpected={command,args}; throw error; }
    data={valuation:{totalItems:0,totalUnits:0,pricedItems:0,unpricedItems:0,value:0,top:[],byCategory:[],
        freshItems:0,staleItems:0,coverage:null,oldestPrice:null,newestPrice:null,freshMinutes:30,nextChange:null},
      state:{inventory_count:0,verified:false,cached_inventory:false}};
  }
  // The Фарм section now lands on the relic planner. Only an explicit visit to
  // that landing permits this request; the routes themselves still need no relic IPC.
  else if (command==='relic_snapshot' && relicLanding) {
    assert.deepEqual(args,{advice:true});
    data={revision:1,inventory:[],traces:null,tables:[],prices:{},wanted:[],keys:{},missing:{}};
  }
  else if (command==='farm_snapshot') {
    routeRequests++;
    data=args.cursor ? {text:text.slice(split),cursor:null} : {text:text.slice(0,split),cursor:'next'};
  }
  else {unexpected=command; throw Error('Unexpected request: '+command);}
  return {ok:true,data};
});
async function check(width,height) {
  const win = new BrowserWindow({width,height,useContentSize:true,frame:false,show:false,
    webPreferences:{offscreen:capture,preload:path.resolve(__dirname,'../native/preload.cjs'),backgroundThrottling:false}});
  const js=code=>win.webContents.executeJavaScript(code);
  const until=async code=>{for(let i=0;i<120;i++){if(await js(code))return;await wait(50);}assert.fail('Timeout: '+code);};
  const click=async (selector,label)=>until(`(()=>{const el=[...document.querySelectorAll(${JSON.stringify(selector)})].find(e=>e.offsetWidth&&!e.disabled&&e.textContent.includes(${JSON.stringify(label)}));if(!el)return false;el.click();return true;})()`);
  const query=async value=>js(`(()=>{const input=document.querySelector('.farm-host input[type=search]');input.value=${JSON.stringify(value)};input.dispatchEvent(new Event('input',{bubbles:true}));})()`);
  const openRoutes=async()=>{
    relicLanding=true;
    await click('button[data-section="farm"]','Фарм');
    await until("document.querySelector('.planning-host .rp')");
    relicLanding=false;
    await click('button[data-route="routes"]','Маршруты');
    await until("document.querySelector('.farm-host input[type=search]')");
  };
  await win.loadFile(path.resolve(__dirname,'../dist/index.html'));
  await openRoutes();
  const calls = routeRequests;
  await query('Amniophysi');
  await until("document.querySelector('.farm-host .item-title h2')?.textContent.includes('Амниофиз')");
  await until("document.querySelector('.farm-host .next')?.textContent.includes('Камбионский дрейф')");
  await click('.record','Амниофиз');
  const facts = await js("document.querySelector('.farm-host .next').innerText");
  for (const fact of ['Отправляйся на рыбалку','Пещеры','Фэсс и Вом','Спари','Эбису']) assert.ok(facts.includes(fact),fact);
  assert.equal(await js("document.querySelectorAll('.farm-host .goal-list .choose').length"),0);
  assert.equal(await js("document.querySelector('.farm-host .brief').innerText.includes('Реликвии')"),false);
  assert.equal(await js("document.querySelector('.farm-host .next h3').getBoundingClientRect().bottom < innerHeight"),true);
  async function snapshot(label) {
    if (!capture) return;
    await win.webContents.executeJavaScript("document.fonts.ready.then(()=>true)");
    await js("new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))");
    win.webContents.invalidate();
    await wait(350);
    fs.writeFileSync(path.join(process.env.TENNO_CHECK_FARM_SHOTS,label+'-public-fixture-'+width+'x'+height+'.png'),
      (await win.webContents.capturePage()).toPNG());
  }
  await snapshot('farm-fish');
  if(payload.items.find(i=>i.name_en==='Amniophysi')?.tradable) {
    await click('.methods button','Покупка');
    await until("document.querySelector('.farm-host .next')?.textContent.includes('Цены продавцов в локальном кэше нет')");
  }
  assert.equal(routeRequests,calls,'Selection and switching methods must not call the backend');
  for(const [term,title] of [['Азурит','Азурит'],['Pyrol','Пирол']]){
    await query(term);
    await until(`document.querySelector('.farm-host .item-title h2')?.textContent.includes(${JSON.stringify(title)})`);
    await js("(()=>{const field=document.querySelector('#farm-quantity');field.value='10';field.dispatchEvent(new Event('input',{bubbles:true}));})()");
    await click('.goals button','Добавить цель');
  }
  await until("document.querySelector('.farm-host .joint')?.textContent.includes('Общая миссия')");
  if (width === 1480) {
    await query('');
    await click('.record','Пирол');
    await until("document.querySelector('.farm-host .item-title h2')?.textContent.includes('Пирол')");
    await snapshot('farm-saved-plan');
  }
  assert.equal(await js(`[...document.querySelectorAll('.farm-host .panes,.farm-host .catalog,.farm-host .focus,.farm-host .schedule')].every(e=>e.clientWidth>0&&e.scrollWidth<=e.clientWidth+1&&e.getBoundingClientRect().right<=innerWidth+1)`),true);
  await click('button[data-section="home"]','Главная');
  await click('button[data-route="events"]','Игровые события');
  await openRoutes();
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
