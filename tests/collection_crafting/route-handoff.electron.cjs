'use strict';
// Run with electron_ui/node_modules/.bin/electron tests/collection_crafting/route-handoff.electron.cjs
// Production renderer/preload, offline fixture backend. Optional: TENNO_CRAFT_CAPTURE points to a screenshot folder.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {setTimeout:wait}=require('node:timers/promises');
const {app,ipcMain,session,BrowserWindow}=require('electron');
const ui=path.resolve(__dirname,'../../electron_ui');
const {forwardApiCall}=require(path.join(ui,'native/api-commands.cjs'));
const profile=fs.mkdtempSync(path.join(os.tmpdir(),'tenno-craft-test-'));
app.setPath('userData',profile);app.setPath('sessionData',profile);
app.commandLine.appendSwitch('disable-background-networking');
app.on('window-all-closed',()=>{});
const id=k=>'/Lotus/Fixture/'+k;
const comp=(k,name,quantity)=>({id:id(k),name,name_ru:name,kind:'component',category:'Resources',quantity});
const recipe=(k,name,parts)=>({...comp(k,name,0),kind:'item',category:'Melee',recipe:{ingredients:parts.map(([k,quantity])=>({id:id(k),quantity})),output:1,credits:1000,seconds:3600}});
const items=[recipe('Decoy','Первый рецепт',[['Other',1]]),recipe('Weapon','Скана',[['Alloy',500],['Absent',2],['Unknown',3]]),
  comp('Alloy','Сплавы',420),comp('Absent','Полимеры',0),comp('Unknown','Морфиды',null),comp('Other','Пластиды',2)];
const convert=i=>({...i,owned:i.quantity,aliases:[],sources:[],price:null});
const routes=[convert(items[5]),{...convert(items[2]),id:'/Lotus/StoreItems/Fixture/Alloy',sources:[
  {kind:'farm',location:'Церера · Габии',mode:'Выживание',conditions:[],source:'Локальная тестовая запись'}]}];
async function run(){
 await app.whenReady();
 session.defaultSession.webRequest.onBeforeRequest(({url},done)=>done({cancel:/^https?:/i.test(url)}));
 for(const channel of ['health','overlay-hotkey-get','desk-hotkey-get','guide-hotkey-get','ocr-hotkey-get'])ipcMain.handle(channel,()=>({}));
 let calls=[],issues=[],win;
 ipcMain.handle('api-call',async(e,name,args)=>{
  assert.equal(e.sender,win.webContents);
  return forwardApiCall({request:async(c,a)=>{
    calls.push(c);
    switch(c){
      case 'status':return {connected:false};
      case 'game_settings':return {linked:false};
      case 'mod_localization_start':return {}; // Inventory tab preloads local labels.
      case 'world':return {cycles:[],fissures:[]};
      case 'inventory':return {items:[],total:0,priced:0,page:0,page_size:100,valuation:{totalItems:0,totalUnits:0,pricedItems:0,unpricedItems:0,value:0,top:[],byCategory:[]},state:{inventory_count:0,verified:false,cached_inventory:false}};
      case 'market_search':return {items:[],total:0,offset:0,categories:[],stale:false};
      case 'collection_snapshot':assert.equal(a.planner,true);return {items,version:'fixture',sales_keys:{}};
      case 'farm_snapshot':return {text:JSON.stringify({items:routes,warnings:[],catalog_incomplete:false})};
      case 'build_snapshot':assert.deepEqual(a.ids,[id('Absent')]);return {text:JSON.stringify({items:[]})};
      default:issues.push(c);throw Error('Unexpected command: '+c);
    }
  }},name,args);
 });
 for(const [w,h] of [[1080,680],[1480,890]]){
   calls=[];issues=[];await session.defaultSession.clearStorageData({storages:['localstorage']});
   win=new BrowserWindow({width:w,height:h,useContentSize:true,show:false,autoHideMenuBar:true,titleBarStyle:'hidden',
    titleBarOverlay:{color:'#08121b',symbolColor:'#dfba7c',height:38},webPreferences:{preload:path.join(ui,'native/preload.cjs'),offscreen:true,backgroundThrottling:false,contextIsolation:true,nodeIntegration:false,sandbox:true}});
   const wc=win.webContents;wc.debugger.attach();
   wc.setWindowOpenHandler(()=>({action:'deny'}));wc.on('preload-error',(_,__,err)=>issues.push(err.message));
   wc.on('render-process-gone',(_,e)=>issues.push(e.reason));
   const js=s=>wc.executeJavaScript(s);
   async function until(s){for(let i=0;i<100;i++){if(await js(s))return;await wait(35);}throw Error('Failed: '+s+' '+JSON.stringify(await js("document.querySelector('.workspace').innerText.slice(-650)")));}
   async function click(s){await until(s);await js('('+s+').click()');}
   async function shot(label){if(!process.env.TENNO_CRAFT_CAPTURE)return;await js('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))');
     const capture=await wc.debugger.sendCommand('Page.captureScreenshot',{format:'png',fromSurface:true});
     fs.mkdirSync(process.env.TENNO_CRAFT_CAPTURE,{recursive:true});fs.writeFileSync(path.join(process.env.TENNO_CRAFT_CAPTURE,label+'-'+w+'x'+h+'.png'),Buffer.from(capture.data,'base64'));}
   const sel=s=>'document.querySelector('+JSON.stringify(s)+')';
   await win.loadFile(path.join(ui,'dist/index.html'));
   for(let i=0;i<3;i++){const [x,y]=await js('[innerWidth,innerHeight]');if(x===w&&y===h)break;const [a,b]=win.getSize();win.setSize(a+w-x,b+h-y);await wait(80);}
   assert.deepEqual(await js('[innerWidth,innerHeight]'),[w,h]);
   await click(sel('button[data-section="inventory"]'));await click(sel('button[data-route="collection"]'));
   await click("[...document.querySelectorAll('.collection .record')].find(e=>e.textContent.includes('Скана'))");
   await until("document.querySelector('.details .hero h2')?.textContent==='Скана'");
   const links=cls=>sel(cls+' button[aria-label="Где добыть: Сплавы"]');
   const part=sel('.details .piece.missing');
   await until(part);
   if(process.env.TENNO_CRAFT_BASELINE){assert.equal(await js("document.querySelectorAll('.farm-link').length"),0);await js(part+".scrollIntoView({block:'center'})");await shot('before-craft');win.destroy();continue;}
   await until(links('.details'));
   assert.equal(await js("document.querySelectorAll('.details button[aria-label=\"Где добыть: Морфиды\"]').length"),0);
   await js(links('.details')+".scrollIntoView({block:'center'})");
   await until("(()=>{const e="+links('.details')+";const r=e.getBoundingClientRect();return e.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));})()");
   await shot('craft');
   await click(links('.details'));
   const route=sel('.farm-host .focus h2');
   await until(route+"?.textContent==='Сплавы'");
   await until("document.querySelector('#farm-quantity')?.value==='500'");
   assert.match(await js("document.querySelector('.focus .item-title').textContent"),/Не хватает\s*80/);
   assert.match(await js("document.querySelector('.focus .next').textContent"),/Церера · Габии/);
   const persist=()=>js("[localStorage.getItem('tenno.craft.targets.v1'),localStorage.getItem('tenno.farm.targets.v1')]");
   assert.deepEqual(await persist(),[null,null]);assert.equal(await js("document.documentElement.scrollWidth>innerWidth"),false);
   await shot('route');
   const back=sel('.craft-return button');await click(back);
   await until("document.querySelector('.details .hero h2')?.textContent==='Скана'");
   await click(sel('.details button[aria-label="Где добыть: Полимеры"]'));
   await until("document.querySelector('.farm-host')?.innerText.includes('Другой предмет не выбран')");
   assert.equal(await js("document.querySelector('.farm-host .focus h2')"),null);await click(back);
   await until("document.querySelector('.details .hero h2')?.textContent==='Скана'");
   await click(sel('.details .craft button.gold'));await until(links('.shortages'));await click(links('.shortages'));
   await until(route+"?.textContent==='Сплавы'");
   assert.equal(await js("document.querySelector('#farm-quantity').value"),'500');
   const [craft,farm]=await persist();assert.deepEqual(JSON.parse(craft),[{id:id('Weapon'),quantity:1}]);assert.equal(farm,null);
   assert.deepEqual(issues,[]);assert.equal(calls.filter(s=>s==='build_snapshot').length,1);
   console.log(w+'x'+h+': exact component + alias, 500 total/420 owned/80 missing, persisted goals unchanged, unknown stock, absent target, return, plan handoff OK');
   win.destroy();
 }
 app.exit(0);
}
run().catch(e=>{console.error(e);app.exit(1);});
