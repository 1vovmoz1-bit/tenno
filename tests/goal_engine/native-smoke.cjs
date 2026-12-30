'use strict';
// Run with electron_ui/node_modules/.bin/electron(.cmd) tests/goal_engine/native-smoke.cjs
// Test-only main + local mock engine. No production profile, Python process, network or WFM.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {setTimeout:wait}=require('node:timers/promises');
const ui=path.resolve(__dirname,'../../electron_ui');
const {forwardApiCall}=require(path.join(ui,'native/api-commands.cjs'));

async function renderCheck(width,height) {
  const expect=(ok,why)=>{if(!ok)throw Error(why);};
  const until=async fn=>{for(let i=0;i<200;i++){const value=fn();if(value)return value;await new Promise(r=>setTimeout(r,25));}throw Error('Missing target: '+fn);};
  const button=(selector,text)=>[...document.querySelectorAll(selector)].find(e=>!e.disabled&&e.textContent.trim()===text);
  expect(window.tenno?.call&&innerWidth===width&&innerHeight===height,'preload or viewport');
  (await until(()=>button('nav button','Цели'))).click();
  const start=await until(()=>button('.tt-goals .pause','Начать цель'));
  const r=start.getBoundingClientRect();
  const x=r.left+r.width/2,y=r.top+r.height/2;
  expect(r.left>=0&&r.right<=width&&r.top>=0&&r.bottom<=height&&
      start.contains(document.elementFromPoint(x,y)),'start clipped/covered');
  expect(document.querySelectorAll('.tt-goals .queue li').length===4,'four real goals');
  const settled=()=>new Promise(r=>setTimeout(r,25));
  const recalc=()=>until(()=>document.querySelector('.tt-goals .recalculate:not(:disabled)'));
  (await recalc()).click(); await settled(); await until(()=>button('.tt-goals .pause','Начать цель'));
  start.click();
  await until(()=>button('.tt-goals .pause','На паузу'));
  (await recalc()).click(); await settled(); await until(()=>button('.tt-goals .pause','На паузу'));
  return {width,height,startHit:[Math.round(x),Math.round(y)],rows:4};
}

async function native() {
  const {app,BrowserWindow,session,ipcMain}=require('electron');
  const temp=fs.mkdtempSync(path.join(os.tmpdir(),'tenno-goal-smoke-'));
  app.setPath('userData',temp);app.setPath('sessionData',temp);
  app.commandLine.appendSwitch('disable-background-networking');
  app.commandLine.appendSwitch('host-resolver-rules','MAP * ~NOTFOUND');
  app.on('window-all-closed',()=>{});
  await app.whenReady();
  session.defaultSession.webRequest.onBeforeRequest((d,done)=>done({cancel:!/^(file|data|blob):/.test(d.url)}));
  let win,finance,log,errors;
  for(const name of ['health','overlay-hotkey-get','desk-hotkey-get','guide-hotkey-get'])
    ipcMain.handle(name,()=>({}));
  ipcMain.handle('api-call',async(e,name,args)=>{
    assert.equal(e.sender,win.webContents);
    const reply=await forwardApiCall({request:async(cmd,a)=>{
      switch(cmd){
        case 'status':return {connected:false};
        case 'world':return {cycles:[],fissures:[]};
        case 'inventory':return {items:[],total:0,priced:0,page:0,page_size:100,
          valuation:{totalItems:0,totalUnits:0,pricedItems:0,unpricedItems:0,value:0,top:[],byCategory:[]},
          state:{inventory_count:0,verified:false,cached_inventory:false}};
        case 'sessions_events':assert.equal(a.action,'snapshot');return {current:null,calendar:[],history:[],settings:{},now:Date.now()/1000};
        case 'goal_money':assert.deepEqual(a,{action:'start'});finance.createdAt=Date.now()/1000;log.push(cmd);return finance;
        case 'goal_snapshot':assert.deepEqual(a,{masteryId:''});log.push(cmd);
          return {finance,items:[],sales:[],warnings:[],build:{items:[],price_ttl:1800},
            wispId:'',defaultMasteryId:'',buyCommitment:null,verified:false};
        default:throw Error('Unexpected API '+cmd);
      }
    }},name,args);
    if(!reply.ok)errors.push(reply.error);
    return reply;
  });
  for(const [w,h] of [[1080,680],[1480,890]]){
    finance={createdAt:null,paused:false,revenue:0,expenses:0,unknown:0};log=[];errors=[];
    win=new BrowserWindow({width:w,height:h,useContentSize:true,show:false,autoHideMenuBar:true,
      titleBarStyle:'hidden',titleBarOverlay:{color:'#08121b',symbolColor:'#dfba7c',height:38},
      webPreferences:{preload:path.join(ui,'native/preload.cjs'),contextIsolation:true,nodeIntegration:false,sandbox:true,backgroundThrottling:false}});
    const wc=win.webContents;
    wc.setWindowOpenHandler(()=>({action:'deny'}));
    wc.on('preload-error',(_,__,e)=>errors.push(e.message));
    wc.on('render-process-gone',(_,e)=>errors.push(e.reason));
    await win.loadFile(path.join(ui,'dist/index.html'));win.show();
    for(let i=0;i<3;i++){const [x,y]=await wc.executeJavaScript('[innerWidth,innerHeight]');
      if(x===w&&y===h)break;const [a,b]=win.getSize();win.setSize(a+w-x,b+h-y);await wait(80);}
    const report=await wc.executeJavaScript('('+renderCheck.toString()+')('+w+','+h+')');
    assert.deepEqual(log,['goal_snapshot','goal_snapshot','goal_money','goal_snapshot','goal_snapshot']);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({ok:true,...report,goalIpc:log}));win.destroy();
  }
  app.exit(0);
}
module.exports={renderCheck};
if(process.versions.electron)native().catch(e=>{console.error(e);require('electron').app.exit(1);});
