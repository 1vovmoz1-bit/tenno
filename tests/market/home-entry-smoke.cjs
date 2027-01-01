'use strict';
// Standalone integration check: production renderer/preload, local read-only fixtures, no accounts or network.
// electron_ui/node_modules/.bin/electron tests/market/home-entry-smoke.cjs [--shots=absolute-dir]
const {app, BrowserWindow, session, ipcMain}=require('electron');
const {setTimeout:wait}=require('node:timers/promises');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {forwardApiCall}=require('../../electron_ui/native/api-commands.cjs');
const ui=path.resolve(__dirname,'../../electron_ui');
const profile=fs.mkdtempSync(path.join(os.tmpdir(),'tenno-home-entry-'));
app.setPath('userData',profile);app.setPath('sessionData',profile);
app.commandLine.appendSwitch('disable-background-networking');
app.commandLine.appendSwitch('host-resolver-rules','MAP * ~NOTFOUND');
app.on('window-all-closed',()=>{});
const shots=process.argv.find(s=>s.startsWith('--shots='))?.slice(8);
const probe=process.argv.includes('--observe');
const item={item_id:'fixture-part',slug:'fixture-part',name:'Висп Прайм: каркас',name_en:'Wisp Prime Chassis',tradable:true,stale:false};
const order={id:'fixture-order',name_ru:item.name,name:item.name,name_en:item.name_en,slug:item.slug,type:'sell',platinum:21,quantity:3,visible:true};
let win,connected=false,calls=[],errors=[];
async function run(){
  await app.whenReady();
  session.defaultSession.webRequest.onBeforeRequest((d,done)=>done({cancel:!/^(file|data|blob):/.test(d.url)}));
  for (const id of ['health','ocr-hotkey-get','overlay-hotkey-get','desk-hotkey-get','guide-hotkey-get']) ipcMain.handle(id,()=>({}));
  ipcMain.handle('api-call',(ev,cmd,args)=>{
    assert.equal(ev.sender,win.webContents);
    calls.push({cmd,args});
    return forwardApiCall({request:async()=>{
      switch(cmd){
        case 'status':return {connected,username:connected?'TestPilot':'',synced:''};
        case 'game_settings':return {linked:false};
        case 'world':return {cycles:[],fissures:[]};
        case 'inventory':return {items:[],total:0,priced:0,page:0,valuation:{totalItems:0,totalUnits:0,pricedItems:0,unpricedItems:0,value:0,top:[],byCategory:[]},state:{inventory_count:0,verified:false,cached_inventory:false}};
        case 'orders':assert.ok(connected);return {orders:[order]};
        case 'order_market':assert.equal(args.id,order.id);return {sell_orders:[],buy_orders:[]};
        case 'market_search':return {items:[item],total:1,offset:0,categories:[],stale:false};
        case 'market_book':assert.equal(args.item_id,item.item_id);assert.equal(args.include_stock,false);return {item,stale:false,ttl:600,checked:Date.now()/1000,buyers:[],sellers:[]};
        default:errors.push(cmd);throw Error('Unexpected API '+cmd);
      }
    }},cmd,args);
  });
  const click=async (wc,selector,clickCount=1)=>{
    const point=await wc.executeJavaScript('('+targetPoint.toString()+')('+JSON.stringify(selector)+')');
    assert.ok(point.hit,'Not visible/clickable: '+selector+' '+JSON.stringify(point));
    for (const type of ['mousePressed','mouseReleased']) await wc.debugger.sendCommand('Input.dispatchMouseEvent',{type,button:'left',clickCount,x:point.x,y:point.y});
    return point;
  };
  async function until(wc,expr){
    for(let i=0;i<120;i++){const value=await wc.executeJavaScript(expr);if(value)return value;await wait(30);}
    throw Error('Not reached: '+expr);
  }
  async function snap(wc,name){
    if(!shots)return;
    await wc.executeJavaScript('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))');
    const capture=await wc.debugger.sendCommand('Page.captureScreenshot',{format:'png',fromSurface:true});
    const bytes=Buffer.from(capture.data,'base64');
    assert.ok(bytes.length>25000,'frame not painted: '+name);
    fs.mkdirSync(shots,{recursive:true});fs.writeFileSync(path.join(shots,name+'.png'),bytes);
  }
  for(const [w,h] of [[1080,680],[1480,890]])for(const auth of [false,true]){
    connected=auth;calls=[];errors=[];
    win=new BrowserWindow({width:w,height:h,useContentSize:true,show:false,autoHideMenuBar:true,titleBarStyle:'hidden',titleBarOverlay:{color:'#08121b',symbolColor:'#dfba7c',height:38},webPreferences:{preload:path.join(ui,'native/preload.cjs'),contextIsolation:true,nodeIntegration:false,sandbox:true,offscreen:true,backgroundThrottling:false}});
    const wc=win.webContents;wc.setWindowOpenHandler(()=>({action:'deny'}));wc.debugger.attach();
    wc.on('preload-error',(_,__,e)=>errors.push(e.message));wc.on('render-process-gone',(_,e)=>errors.push(e.reason));
    await win.loadFile(path.join(ui,'dist/index.html'));
    for(let i=0;i<4;i++){const [x,y]=await wc.executeJavaScript('[innerWidth,innerHeight]');
      if(x===w&&y===h)break;const [a,b]=win.getSize();win.setSize(a+w-x,b+h-y);await wait(60);}
    assert.deepEqual(await wc.executeJavaScript('[innerWidth,innerHeight]'),[w,h]);
    await until(wc,auth?'!!document.querySelector(".mini-order")':'document.querySelector(".overview-empty")?.textContent.includes("после входа")');
    await wc.executeJavaScript('document.fonts.ready.then(()=>true)');await wait(100);
    const prefix=(probe?'before':'after')+'-'+w+'x'+h;
    const search='.tt-open-market',arrow='.mini-order',panel='.overview-order-panel',input='input[aria-label="Поиск по каталогу WFM"]';
    const find=async s=>wc.executeJavaScript('!!document.querySelector('+JSON.stringify(s)+')');
    const result={w,h,auth};
    if(!auth){
      result.homeEntry=await find(search);
      await snap(wc,prefix+'-home');
      if(!probe)assert.ok(result.homeEntry,'Home needs an explicit price search');
      if(result.homeEntry){
        const p=await click(wc,search);result.searchHit=[p.x,p.y];result.actionFont=p.font;
        await until(wc,'document.activeElement?.matches('+JSON.stringify(input)+')');
        await wc.debugger.sendCommand('Input.insertText',{text:'Висп'});
        await until(wc,'document.querySelector(".catalog-list")?.getAttribute("aria-busy")==="false" && document.querySelector("input[type=search]")?.value==="Висп"');
        await click(wc,'.catalog-row');await until(wc,'!!document.querySelector(".quote-side")');
        assert.equal(calls.filter(c=>c.cmd==='market_search').length,2);
        assert.equal(calls.filter(c=>c.cmd==='market_book').length,1);
        assert.equal(calls.filter(c=>['orders','order_market','market_preview','market_confirm'].includes(c.cmd)).length,0);
        result.queryPath=calls.filter(c=>c.cmd==='market_search').map(c=>c.args.query);
        assert.deepEqual(result.queryPath,['','Висп']);await snap(wc,prefix+'-market');
      }
    }else{
      await click(wc,'.overview-order-row .order-name');
      assert.equal(await find(panel),false,'legacy single click on row should not open');
      const p=await click(wc,arrow);await wait(320);
      result.arrowOpened=await find(panel);result.arrowHit=[p.x,p.y];result.hitSize=[p.width,p.height];
      if(!probe){
        assert.ok(result.arrowOpened,'explicit row action must open on one click');
        assert.equal(calls.filter(c=>c.cmd==='order_market').length,1);
        assert.equal(await wc.executeJavaScript('document.querySelector(".overview-order-identity strong")?.textContent'),item.name);
        await snap(wc,prefix+'-order');
        await click(wc,'.overview-order-close');
        await wc.executeJavaScript('document.querySelector(".mini-order").focus()');
        for(const type of ['keyDown','keyUp'])await wc.debugger.sendCommand('Input.dispatchKeyEvent',{type,key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
        await until(wc,'!!document.querySelector(".overview-order-panel")');
        assert.equal(calls.filter(c=>c.cmd==='order_market').length,2);
        await click(wc,'.overview-order-close');
        await click(wc,'.overview-order-row .order-name');
        await click(wc,'.overview-order-row .order-name',2);
        await until(wc,'!!document.querySelector(".overview-order-panel")');
        assert.equal(calls.filter(c=>c.cmd==='order_market').length,3);
      }
    }
    result.overflow=await wc.executeJavaScript('document.documentElement.scrollWidth>innerWidth||document.querySelector(".workspace").scrollWidth>document.querySelector(".workspace").clientWidth+1');
    assert.equal(result.overflow,false);assert.deepEqual(errors,[]);
    console.log(JSON.stringify(result));win.destroy();
  }
}
function targetPoint(sel){
  const el=document.querySelector(sel),r=el.getBoundingClientRect();
  const x=Math.floor(r.left+r.width/2),y=Math.floor(r.top+r.height/2);
  return {x,y,width:Math.round(r.width),height:Math.round(r.height),font:getComputedStyle(el).fontSize,hit:el.contains(document.elementFromPoint(x,y))};
}
run().then(()=>app.exit(0)).catch(e=>{console.error(e);app.exit(1);});
