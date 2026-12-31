// Run from the repository root after vite build:
// Optionally set TENNO_TEST_IMAGE_ROOT to a populated QA database-images directory.
// electron_ui\node_modules\electron\dist\electron.exe tests\planning\windows.cjs
const {app,BrowserWindow,ipcMain,session,protocol}=require('electron');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {PythonEngine}=require('../../electron_ui/native/backend.cjs');
const {forwardApiCall}=require('../../electron_ui/native/api-commands.cjs');
const {imageCachePath,imageUrl,imageType}=require('../../electron_ui/native/image-cache.cjs');
const imageRoot=process.env.TENNO_TEST_IMAGE_ROOT;
protocol.registerSchemesAsPrivileged([{scheme:'tenno-image',privileges:{standard:true,secure:true,supportFetchAPI:true}}]);
const root=path.resolve(__dirname,'../..');
const temp=fs.mkdtempSync(path.join(os.tmpdir(),'tenno-planning-'));
const out=path.join(root,'build_logs',imageRoot?'planning':'planning-fallback');
fs.mkdirSync(out,{recursive:true});
app.setPath('userData',temp);
app.commandLine.appendSwitch('force-device-scale-factor','1');
const engine=new PythonEngine({root:temp});
fs.writeFileSync(path.join(temp,'electron_bridge.py'),
  "import runpy;runpy.run_path("+JSON.stringify(path.join(__dirname,'offline.py'))+",run_name='__main__')");
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let win;
const calls=[];
async function run(){
  engine.start();
  session.defaultSession.webRequest.onBeforeRequest({urls:['http://*/*','https://*/*']},(_,cb)=>cb({cancel:true}));
  session.defaultSession.protocol.handle('tenno-image',async request=>{
    const params=new URL(request.url).searchParams;
    const key=params.get('key');
    if(imageRoot && params.get('scope')==='database' && imageUrl(key)){
      try{
        const data=await fs.promises.readFile(imageCachePath(imageRoot,key));
        return new Response(data,{headers:{'Content-Type':imageType(key)}});
      }catch{ /* Missing art exercises the fallback in offline runs. */ }
    }
    return new Response(null,{status:404});
  });
  ipcMain.handle('api-call',(_e,cmd,args)=>{
    calls.push(cmd);
    if(['collection_snapshot','relic_snapshot','craft_reserve_preview','craft_reserve_confirm'].includes(cmd))
      return forwardApiCall(engine,cmd,args);
    if(['inventory','item_database','status','world'].includes(cmd))
      return {ok:true,data:{items:[],cycles:[],fissures:[],total:0,priced:0,page:0}};
    return {ok:false,error:'Offline test: '+cmd};
  });
  for(const key of ['health','guide-hotkey-get','overlay-hotkey-get'])ipcMain.handle(key,()=>({}));
  win=new BrowserWindow({width:1480,height:890,frame:false,useContentSize:true,show:false,focusable:process.argv.includes('--inspect-ui'),
    webPreferences:{preload:path.join(root,'electron_ui/native/preload.cjs'),backgroundThrottling:false,sandbox:true,contextIsolation:true,nodeIntegration:false}});
  const web=win.webContents;
  web.on('render-process-gone',(_event,details)=>{console.error(details.reason);app.exit(1);});
  const js=code=>web.executeJavaScript(code);
  const until=async expr=>{
    for(let i=0;i<120;i++){if(await js(expr))return;await wait(50);}
    throw Error('Timed out: '+expr+' '+(await js('document.body.innerText.slice(-450)')));
  };
  const button=async text=>{
    const ref=`Array.from(document.querySelectorAll('button')).find(b=>b.textContent.trim()===${JSON.stringify(text)})`;
    await until(ref+'!=null && !'+ref+'.disabled');
    await js(ref+'.click()');await wait(100);
  };
  const search=async(selector,words,result)=>{
    for(const word of ['never-match-0924',...words]){
      await js(`{const input=document.querySelector('${selector}');input.value='${word}';input.dispatchEvent(new Event('input',{bubbles:true}));}`);
      await until(`!!document.querySelector('${result}')===${word!=='never-match-0924'}`);
    }
  };
  const capture=async name=>{
    if(imageRoot)await js("Promise.all(Array.from(document.querySelectorAll('.collection img'), i=>i.decode())).then(()=>true)");
    await js('document.fonts.ready.then(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true)))))');
    await wait(260);
    fs.writeFileSync(path.join(out,name+'.png'),(await web.capturePage(undefined,{stayHidden:true})).toPNG());
    const overflow=await js("document.querySelector('.workspace').scrollWidth-document.querySelector('.workspace').clientWidth");
    assert.ok(overflow<=1,'Horizontal overflow '+overflow);
  };
  await win.loadFile(path.join(root,'electron_ui/dist/index.html'));
  if(process.argv.includes('--inspect-ui'))win.showInactive();
  await button('База предметов');await button('Коллекция и крафт');
  await until("!!document.querySelector('.collection .record')");
  const checkArt=async keys=>{
    await until("document.querySelectorAll('.details img').length==="+keys.length);
    assert.deepEqual(await js("[...document.querySelectorAll('.details img')].map(i=>new URL(i.src).searchParams.get('key'))"),keys);
    await until(imageRoot
      ? "[...document.querySelectorAll('.details img')].every(i=>i.complete && i.naturalWidth>0 && !i.hidden)"
      : "[...document.querySelectorAll('.details img')].every(i=>i.hidden && i.nextElementSibling.offsetWidth>0)");
  };
  await search('.collection input',['Cortege','Кортеж'],'.collection .record');
  await checkArt(['ThanotechArchGun.png','blueprint.png','RepairedEntratiMechGunBarrel.png','RepairedEntratiMechGunReceiver.png','RepairedEntratiMechGunStock.png']);
  assert.equal(await js("document.querySelectorAll('.stock-note').length"),1);
  assert.equal(await js("document.querySelectorAll('.piece.uncertain').length"),4);
  await capture('cortege-1480');
  win.setContentSize(1080,680);
  await capture('cortege-1080');
  win.setContentSize(1480,890);
  await button('Добавить в план');
  await until("!!document.querySelector('.plan .unverified')");
  assert.equal(await js("document.querySelectorAll('.plan .shortage').length"),0);
  await button('Очистить');
  await search('.collection input',['Braton','Брэйтон','Braton Prime Blueprint','Чертёж Брэйтон'],'.collection .record');
  assert.equal(await js("document.querySelectorAll('.collection .record').length"),1);
  assert.ok(await js("document.querySelector('.record').innerText.includes('Брэйтон Прайм · Чертёж')"));
  assert.equal(await js("document.querySelector('.record .qty').innerText"),'×1');
  assert.equal(await js("document.querySelectorAll('.ingredients .piece').length"),5);
  await checkArt(['BratonPrime.png','blueprint.png','GenericGunPrimeBarrel.png','GenericGunPrimeReceiver.png','GenericGunPrimeStock.png','ComponentCell.png']);
  assert.equal(await js("document.querySelectorAll('.piece.missing').length"),1);
  await js("document.querySelector('.collection input').value='Ствольная коробка';document.querySelector('.collection input').dispatchEvent(new Event('input',{bubbles:true}))");
  await until("!document.querySelector('.collection .record')");
  await button('Сбросить');
  await button('Мастерство');
  await until("document.querySelector('.collection .record .qty').innerText==='×0'");
  await button('Крафт');
  await button('Добавить в план');
  await until("document.querySelector('.plan').innerText.includes('Не хватает')");
  await wait(600);
  await capture('collection-1480');
  await button('Проверить резервы');
  await until("!!document.querySelector('dialog .changes b')");
  await capture('reserve');
  await button('Отмена');
  assert.equal(calls.includes('craft_reserve_confirm'),false);
  await button('Проверить резервы');await button('Подтвердить резерв');
  await until("!document.querySelector('dialog').open");
  assert.equal(calls.filter(x=>x==='craft_reserve_confirm').length,1);
  win.setContentSize(1280,720);
  await capture('collection-1280');
  win.setContentSize(1080,680);
  await capture('collection-1080');
  assert.ok(await js("[...document.querySelectorAll('.piece .stock')].every(i=>i.getBoundingClientRect().bottom<=document.querySelector('.craft').getBoundingClientRect().top)"),'Stock obscured by controls');
  assert.ok(await js("document.querySelector('.craft .gold').getBoundingClientRect().bottom<=document.querySelector('.collection').getBoundingClientRect().bottom"),'Craft controls clipped');
  await button('План крафта · 1 ↓');
  await capture('plan-1080');
  assert.ok(await js("document.querySelector('.sum .gold').getBoundingClientRect().bottom<=innerHeight"));
  await button('Проверить резервы');
  await until("document.querySelector('dialog').innerText.includes('уже в резерве')");
  await button('Закрыть');
  await button('Реликвии и события');await button('Планировщик реликвий');
  await until("!!document.querySelector('.rp .wish')");
  assert.equal(await js("document.querySelectorAll('.rp .result').length"),1);
  assert.ok(await js("document.querySelector('.rp .balance').innerText.includes('125')"));
  await search('.rp input',['Ash Prime','Эш Прайм','Лит C3','Lith C3',''],'.rp .result');
  await js("document.querySelector('.rp .wish').click()");
  await capture('relics-1080');
  await js("document.querySelector('.rp .decision-detail').scrollIntoView({block:'end'})");
  await capture('rewards-1080');
  await js("document.querySelector('.rp .source').open=true");
  assert.ok(await js("document.querySelector('.rp .source').innerText.includes('UTC')"));
  win.setContentSize(1480,890);
  await js("document.querySelector('.workspace').scrollTop=0");
  await capture('relics-1480');
  await js("document.querySelector('.rp .source .op').click()");
  await until("document.querySelector('.planning-host').innerText.includes('Offline test: relic_contents')");
  assert.ok(await js("!!document.querySelector('.rp .wish[aria-pressed=true]')"));
  await button('События и OCR');await button('Планировщик реликвий');
  await until("!!document.querySelector('.rp .wish[aria-pressed=true]')");
  await button('База предметов');await button('Коллекция и крафт');
  await until("!!document.querySelector('.plan .target')");
  await button('Мастерство');
  await until("document.querySelector('.mastery')?.innerText.includes('По опыту профиля')");
  assert.equal(calls.some(x=>/order|market|publish/.test(x)),false);
  console.log('PASS',calls.join(','));
}
app.whenReady().then(run).then(()=>{
  if(!process.argv.includes('--inspect-ui')){engine.stop();app.quit();}
}).catch(async e=>{
  console.error(e);
  if(win)fs.writeFileSync(path.join(out,'failure.png'),(await win.webContents.capturePage()).toPNG());
  engine.stop();app.exit(1);
});
app.on('before-quit',()=>engine.stop());
