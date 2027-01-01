'use strict';
// Run with electron_ui/node_modules/.bin/electron tests/build_completeness/action-smoke.cjs after npm run build.
// Production renderer + preload, local test data, ephemeral profile. Optional TENNO_UX_EVIDENCE: directory for PNGs.
const {app,BrowserWindow,ipcMain,session}=require('electron');
const {mkdtempSync,mkdirSync,writeFileSync,rmSync}=require('node:fs'),path=require('node:path'),os=require('node:os');
const assert=require('node:assert/strict');
const qa=mkdtempSync(path.join(os.tmpdir(),'tenno-build-actions-'));
process.once('exit',()=>{if(path.dirname(qa)===os.tmpdir()&&/^tenno-build-actions-[\w-]+$/.test(path.basename(qa))){try {rmSync(qa,{recursive:true,force:true});}catch { /* Electron may still hold its cache on Windows. */ }}});
app.setPath('userData',qa); app.setPath('sessionData',qa);
app.commandLine.appendSwitch('disable-background-networking');
app.on('window-all-closed',()=>{});
const ui=path.resolve(__dirname,'../../electron_ui');
const frame={id:'/Lotus/Powersuits/Jade/Jade',kind:'equipment',category:'Warframes',group:'Warframes',type:'Warframe',tags:[],accepts:['warframe','aura'],sockets:['aura','aura','exilus'],max_capacity:60,name_ru:'Джейд',name_en:'Jade',stacks:[],prices:[],sources:[]};
const build={name:'Джейд · проверка импорта',equipment:[{id:frame.id,capacity:30,slots:[]}]};
const pic=process.env.TENNO_UX_EVIDENCE;
const modal='dialog[open]';
async function run(){
  await app.whenReady();
  for(const n of ['health','overlay-hotkey-get','desk-hotkey-get','guide-hotkey-get','ocr-hotkey-get'])ipcMain.handle(n,()=>({}));
  const calls=[];
  ipcMain.handle('api-call',(_e,c)=>{
    calls.push(c); let data;
    switch(c){
      case 'status':data={connected:false};break;
      case 'inventory':data={items:[],total:0,priced:0,page:0,page_size:100,valuation:{totalItems:0,totalUnits:0,pricedItems:0,unpricedItems:0,value:0,top:[],byCategory:[]},state:{inventory_count:0,verified:false,cached_inventory:false}};break;
      case 'game_settings':data={linked:false};break;
      case 'world':data={cycles:[],fissures:[]};break;
      case 'build_catalog':data={missing:[]};break;
      case 'build_snapshot':data={text:JSON.stringify({verified:true,items:[frame],price_ttl:1800}),cursor:null};break;
      case 'build_validate':data={valid:true};break;
      default:return {ok:false,error:'Тестовый источник недоступен: '+c};
    }return {ok:true,data};
  });
  for (const [width,height] of [[1080,680],[1480,890]]) {
    const ses=session.fromPartition('build-actions-'+width);
    ses.webRequest.onBeforeRequest((d,done)=>done({cancel:!/^(file|blob|data):/.test(d.url)}));
    const win=new BrowserWindow({width,height,show:false,autoHideMenuBar:true,titleBarStyle:'hidden',
      titleBarOverlay:{color:'#08121b',symbolColor:'#dfba7c',height:38},webPreferences:{session:ses,
      preload:path.join(ui,'native/preload.cjs'),sandbox:true,contextIsolation:true,nodeIntegration:false,backgroundThrottling:false}});
    const web=win.webContents;
    web.setWindowOpenHandler(()=>({action:'deny'}));
    const js=(body,...args)=>web.executeJavaScript('('+body.toString()+')('+args.map(a=>JSON.stringify(a)).join(',')+')');
    const until=async(fn,...args)=>{for(let i=0;i<60;i++){let result=await js(fn,...args);if(result)return result;await new Promise(r=>setTimeout(r,40));}throw Error('Missing: '+fn);};
    const shot=async label=>{if(pic){await js(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true)))));await new Promise(r=>setTimeout(r,100));mkdirSync(pic,{recursive:true});writeFileSync(path.join(pic,width+'x'+height+'-'+label+'.png'),(await web.capturePage()).toPNG());}};
    await win.loadFile(path.join(ui,'dist/index.html'));
    await until(()=>{const b=[...document.querySelectorAll('nav button')].find(x=>x.textContent.trim()==='Билды');if(b){b.click();return true;}});
    await until(()=>document.querySelector('.builds header .file-tools')&&!document.querySelector('.builds .save-state')?.textContent.includes('Загрузка'));
    await shot('builds');
    const toolbar=await js(()=>{const header=document.querySelector('.builds header'),imp=[...header.querySelectorAll('button')].find(b=>/Импорт/.test(b.textContent));
      const hit=el=>{const r=el?.getBoundingClientRect();return !!r&&r.width>0&&r.right<=innerWidth&&r.left>=0&&el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));};
      return {visible:hit(imp)&&!imp.closest('details'),menuClosed:!header.querySelector('details').open,overflow:document.documentElement.scrollWidth>innerWidth,
              viewport:[innerWidth,innerHeight],buttons:[...header.querySelectorAll('.build-files button,.save')].map(hit),titleWidth:header.querySelector('.build-title input').clientWidth};});
    assert.ok(toolbar.visible&&toolbar.menuClosed,'Импорт билда скрыт в меню');
    assert.ok(!toolbar.overflow&&toolbar.buttons.every(Boolean)&&toolbar.titleWidth>65,'Недоступны элементы шапки: '+JSON.stringify(toolbar));
    await until(()=>{const el=document.querySelector('.build-files button[aria-label="Импорт билда"]:not(:disabled)');if(!el)return false;el.focus();el.click();return true;});
    await until(m=>!!document.querySelector(m+' textarea'),modal);
    await shot('import');
    await js((m,data)=>{const modal=document.querySelector(m),text=modal.querySelector('textarea');text.value=JSON.stringify({version:1,build:data});text.dispatchEvent(new Event('input',{bubbles:true}));[...modal.querySelectorAll('button')].find(b=>b.textContent.trim()==='Открыть черновик').click();},modal,build);
    await until(()=>document.querySelector('.build-title input')?.value==='Джейд · проверка импорта');
    const keys=()=>({build:localStorage.getItem('tenno.builds.v1'),farm:localStorage.getItem('tenno.farm.targets.v1')});
    assert.deepEqual(await js(keys),{build:null,farm:null},'Импорт не должен сохранять билд или цели');
    const label=await until(()=>{const el=document.querySelector('.builds aside .farm-action:not(:disabled)');if(!el)return null;el.scrollIntoView({block:'nearest'});return el.innerText.replace(/\s+/g,' ').trim();});
    assert.match(label,/Сохранить билд/);assert.match(label,/фарма/);assert.match(label,/1/);
    await until(()=>!!document.querySelector('.builds .farm-action').closest('aside').querySelector('.legend'));
    await js(()=>document.querySelector('.builds aside .farm-action').scrollIntoView({block:'nearest'}));
    assert.ok(await js(()=>{const el=document.querySelector('.builds aside .farm-action'),r=el.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight&&el.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));}),'Действие фарма перекрыто');
    await shot('farm-draft');
    if(width===1080){
      await js(()=>document.querySelector('.builds .save').click());
      await until(()=>!!document.querySelector('.builds .save-state.saved'));
      const cleanLabel=await js(()=>document.querySelector('.builds aside .farm-action').innerText);
      assert.match(cleanLabel,/фарм/);assert.doesNotMatch(cleanLabel,/Сохранить/);
      assert.equal((await js(keys)).farm,null,'Обычное сохранение не добавляет цели');
    }
    await js(()=>document.querySelector('.builds aside .farm-action').click());
    const saved=await until(()=>localStorage.getItem('tenno.farm.targets.v1')&&localStorage.getItem('tenno.builds.v1'));
    assert.equal(JSON.parse(saved).length,1);assert.deepEqual(JSON.parse((await js(keys)).farm),[{id:frame.id,quantity:1}]);
    console.log(JSON.stringify({size:win.getSize(),toolbar,label,programmaticValidation:calls.filter(c=>c==='build_validate').length}));
    win.destroy();
  }
  app.exit(0);
}
run().catch(e=>{console.error(e);app.exit(1);});
