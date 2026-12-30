'use strict';
// Run with Electron after vite build. Only native test windows and synthetic inputs.
// Never start main.cjs, PythonEngine, game capture, global shortcuts or the system clipboard.
const {app,BrowserWindow,ipcMain}=require('electron');
const {createDesk,registerDesk}=require('../native/trade-desk.cjs');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {setTimeout:wait}=require('node:timers/promises');
const folder=path.resolve(process.argv[2]||'build_logs/trade-desk');
fs.mkdirSync(folder,{recursive:true});
app.setPath('userData',path.join(folder,'profile'));
const rows=[
  ['Nova_Orion','Усиление',5,12,2,'waiting'],
  ['Lumen-08','Миса Прайм: Чертёж',null,35,1,'waiting'],
  ['Silva_77','Аккумулятор Мистификатора',null,null,null,'waiting'],
  ['Void.Drift','Поток Прайм',10,90,1,'done'],
  ['Ghost-04','Фэз',0,7,1,'cancelled']
].map(([sender,item,rank,price,quantity,status],i)=>({id:String(i),sender,item,rank,price,quantity,status,
  stamp:new Date(2026,1,1,21,48-i*2,35-i*3).getTime()/1000}));

app.whenReady().then(async()=>{
  const mock=new BrowserWindow({width:840,height:500,show:false,backgroundColor:'#101a24',frame:false});
  await mock.loadURL('about:blank');
  mock.show();
  mock.focus();
  await wait(250);
  const engine={async request(command,{id,status,source}){
    if(command==='desk_restore'){
      // Emulate the game focus service without touching another application's window.
      assert.equal(source,desk.win.getNativeWindowHandle().readUInt32LE());
      mock.focus();
      return true;
    }
    if(command==='desk_foreground')return mock.isFocused()?mock.getBounds():null;
    if(command==='desk_status'){rows.find(r=>r.id===id).status=status;return true;}
    assert.equal(command,'desk_view');
    const check=id==='1'?{available:1,reason:'Цена в ордере — 40 пл. за 1 шт.'}:
      id==='2'?{reason:'Уточни цену за штуку. Уточни количество.'}:
      {matched:true,lot:1,lot_price:12,listed:3,available:3};
    const item=rows[Number(id||0)];
    const order={id:'mine',type:'sell',name_ru:item.item,rank:item.rank,quantity:5,platinum:check.lot_price||40};
    return {rows,id:item.id,check,orders:[order],stock:{available:check.available,reserved:0},
      selected:'mine',candidates:['mine'],reason:check.reason};
  }};
  let clipboard='';
  const desk=createDesk({BrowserWindow,engine,screen:{screenToDipRect:(_,r)=>r},
    dev:false,blocked:()=>false,onError:assert.fail});
  registerDesk(ipcMain,desk,engine,{writeText:text=>{clipboard=text;}});
  await desk.toggle();
  const win=desk.win;
  assert.ok(win?.isFocused(),'desk failed to focus');
  const js=code=>win.webContents.executeJavaScript(code);
  const capture=async name=>{
    await wait(750);
    const image=await win.webContents.capturePage();
    fs.writeFileSync(path.join(folder,name+'.png'),image.toPNG());
    console.log(name,image.getSize(),await js(`[...document.querySelectorAll('.sheet,main')].map(e=>[e.clientHeight,e.scrollHeight,e.clientWidth,e.scrollWidth])`));
  };
  for(let i=0;i<60 && !await js("!!document.querySelector('.deal .primary')");i++)await wait(50);
  await capture('trade-desk');
  assert.match(await js('document.body.innerText'),/5 → 3/);
  await js("document.querySelector('.replies button').click()");
  await wait(100);
  assert.equal(clipboard,'/w Nova_Orion Сейчас приглашу');
  await js("document.querySelector('.states .done').click()");
  await wait(100);
  assert.equal(rows[0].status,'done');
  await js("document.querySelectorAll('.inbox button')[1].click()");
  await capture('mismatch');
  assert.match(await js('document.body.innerText'),/Цена в ордере/);
  await js("document.querySelectorAll('.inbox button')[2].click()");
  await wait(100);
  assert.match(await js('document.body.innerText'),/Уточни количество/);
  await js("window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))");
  await wait(300);
  assert.equal(desk.win,null);
  assert.ok(mock.isFocused(),'focus did not return to previous window');
  console.log('PASS Windows: render, copy, status, mismatch, unknown, Esc, return focus');
  app.exit(0);
}).catch(error=>{console.error(error);app.exit(1);});
