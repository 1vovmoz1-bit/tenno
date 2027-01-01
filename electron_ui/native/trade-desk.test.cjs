'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {EventEmitter}=require('node:events');
const fs=require('node:fs');
const path=require('node:path');
const os=require('node:os');
const {createDesk,registerDesk}=require('./trade-desk.cjs');
const {loadHotkey,saveHotkey,rebindHotkey}=require('./world-overlay-utils.cjs');

function fixture(preview=()=>({ticket:'one-use'})){
  const calls=[],writes=[],handlers={};
  let active=true,blocked=false;
  class Window extends EventEmitter{
    constructor(options){
      super();
      this.options=options;
      this.webContents=Object.assign(new EventEmitter(),{setWindowOpenHandler(){}});
    }
    getNativeWindowHandle(){return Buffer.from([42,0,0,0]);}
    setAlwaysOnTop(){} setBounds(){} show(){} loadFile(){}
    isDestroyed(){return !!this.destroyed;}
    focus(){this.focused=true;}
    isFocused(){return this.focused;}
    close(){this.destroyed=true;this.emit('closed');}
  }
  const engine={request:async(command,args)=>{
    calls.push({command,args});
    if(command==='desk_preview')return preview(command,args);
    if(command==='market_confirm')return {message:'Готово',order_id:'verified-id',mutation_confirmed:true,uncertain:false,
      orders:['private'],state:{private:true}};
    if(command==='desk_foreground')return active?{x:-900,y:40,width:810,height:500}:null;
    return true;
  }};
  const desk=createDesk({BrowserWindow:Window,engine,screen:{screenToDipRect:(_,r)=>r},
    blocked:()=>blocked,onError:assert.fail});
  registerDesk({handle:(name,fn)=>{handlers[name]=fn;}},desk,engine,{writeText:text=>writes.push(text)});
  return {desk,calls,writes,handlers,block:()=>blocked=true,leave:()=>active=false};
}

test('open only in foreground, never over another overlay, Alt+Tab does not reclaim focus',async()=>{
  const f=fixture();
  await f.desk.toggle();
  const win=f.desk.win;
  assert.equal(win.isFocused(),true);
  assert.equal(win.options.webPreferences.sandbox,true);
  assert.equal(win.options.x,-859);
  win.emit('blur');
  assert.equal(f.desk.win,null);
  assert.deepEqual(f.calls.map(x=>x.command),['desk_foreground','desk_foreground']);
  f.leave();
  await f.desk.toggle();
  assert.equal(f.desk.win,null);
  const g=fixture();
  g.block();
  await g.desk.toggle();
  assert.equal(g.desk.win,null);
  assert.equal(g.calls.length,0);
});

test('desk IPC is scoped, reply is clipboard only and Esc restores the captured game',async()=>{
  const {desk,calls,writes,handlers}=fixture();
  await desk.toggle();
  const event={sender:desk.win.webContents};
  assert.throws(()=>handlers['desk-copy']({sender:{}},'reply'),/Нет доступа/);
  assert.throws(()=>handlers['desk-copy'](event,'a\nb'),/ответ/);
  handlers['desk-copy'](event,'Сейчас приглашу');
  assert.deepEqual(writes,['Сейчас приглашу']);
  await handlers['desk-status'](event,'one','done');
  await handlers['desk-close'](event);
  assert.equal(desk.win,null);
  assert.deepEqual(calls.slice(2),[{command:'desk_status',args:{id:'one',status:'done'}},
    {command:'desk_restore',args:{source:42}}]);
  assert.throws(()=>handlers['desk-status'](event,'one','waiting'),/Нет доступа/);
});

test('desk, guide, world and reward shortcuts remain distinct in both directions',t=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'desk-hotkeys-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const keys=['desk',true,false].map(kind=>loadHotkey(dir,kind));
  assert.equal(new Set(keys).size,3);
  for(const old of keys){
    const other=[...keys.filter(k=>k!==old),loadHotkey(dir,'ocr')];
    for(const value of other){
      assert.equal(rebindHotkey({old,other,value,active:true,register:assert.fail}).ok,false);
    }
  }
  saveHotkey(dir,'Control+Shift+F8','desk');
  assert.equal(loadHotkey(dir,'desk'),'Control+Shift+F8');
  assert.equal(loadHotkey(dir,true),keys[1]);
  assert.equal(loadHotkey(dir),keys[2]);
});

test('the Electron entry point never starts a second whisper watcher',()=>{
  const main=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
  assert.doesNotMatch(main,/TradeLogWatcher|watcher\.start\(|request\('inquiry'/);
  assert.match(main,/event\.event==='wfm_whisper'/);
});

test('catalog reads are small and scoped, default book never requests private stock',async()=>{
  const {desk,handlers,calls}=fixture();
  await desk.toggle();
  const event={sender:desk.win.webContents};
  assert.throws(()=>handlers['desk-search'](event,{query:'a',limit:13}),/страница/);
  assert.throws(()=>handlers['desk-book'](event,{item_id:'a',command:'orders'}),/параметры/);
  for(const force of ['true',1,null,undefined])
    assert.throws(()=>handlers['desk-search'](event,{query:'a',force}),/режим обновления/);
  await handlers['desk-search'](event,{query:'зуб'});
  await handlers['desk-search'](event,{query:'зуб',force:true});
  await handlers['desk-book'](event,{item_id:'a',rank:0});
  await handlers['desk-book'](event,{item_id:'a',charges:1,include_stock:true,force:true});
  await handlers['desk-refresh'](event);
  assert.deepEqual(calls.slice(2),[
    {command:'market_search',args:{query:'зуб',category:'all',offset:0,limit:8}},
    {command:'market_search',args:{query:'зуб',category:'all',offset:0,limit:8,force:true}},
    {command:'market_book',args:{item_id:'a',rank:0,include_stock:false}},
    {command:'market_book',args:{item_id:'a',charges:1,include_stock:true,force:true}},
    {command:'orders',args:undefined}
  ]);
});

test('only latest preview in the same live desk can submit once',async()=>{
  let finish;
  const {desk,handlers,calls}=fixture((_,args)=>args.wait?
    new Promise(resolve=>{finish=resolve;}):{ticket:args.ticket});
  await desk.toggle();
  let event={sender:desk.win.webContents};
  const confirm=t=>handlers['desk-confirm'](event,t),preview=a=>handlers['desk-preview'](event,a);
  await assert.rejects(confirm('main-ticket'),/этом окне/);
  const old=preview({wait:true});
  await assert.rejects(confirm(undefined),/этом окне/);
  await preview({ticket:'latest-desk'});
  finish({ticket:'stale-desk'});
  await assert.rejects(old,/закрыт/);
  await assert.rejects(confirm('stale-desk'),/этом окне/);
  desk.close();await desk.toggle();event={sender:desk.win.webContents};
  await assert.rejects(confirm('latest-desk'),/этом окне/);
  await preview({ticket:'new-desk'});
  const next=confirm('new-desk');
  await assert.rejects(confirm('new-desk'),/этом окне/);
  assert.deepEqual(await next,{message:'Готово',order_id:'verified-id',mutation_confirmed:true,uncertain:false});
  assert.equal(calls.filter(c=>c.command==='market_confirm').length,1);
});

test('desk only exposes scoped review then a ticket, never a caller-selected command',async()=>{
  const {desk,handlers,calls}=fixture();
  await desk.toggle();
  const event={sender:desk.win.webContents};
  const action={action:'close',id:'mine',quantity:2,actual_total:24};
  for(const name of ['preview','confirm','refresh','view','search','book'])
    assert.throws(()=>handlers['desk-'+name]({sender:{}},action),/Нет доступа/);
  await handlers['desk-view'](event,'row','mine',false);
  await handlers['desk-preview'](event,action);
  await handlers['desk-confirm'](event,'one-use');
  assert.deepEqual(calls.slice(2),[
    {command:'desk_view',args:{id:'row',order_id:'mine',manual:false}},
    {command:'desk_preview',args:action},
    {command:'market_confirm',args:{ticket:'one-use',confirmed:true}}
  ]);
});

test('hotkey opens the displayed inquiry once, then respects explicit choices',async()=>{
  const {desk,handlers,calls}=fixture();
  await desk.openInquiry('displayed');
  const event={sender:desk.win.webContents};
  await handlers['desk-view'](event,null,'',false);
  await handlers['desk-view'](event,'other','',false);
  await handlers['desk-view'](event,null,'',true);
  assert.deepEqual(calls.slice(2).map(c=>c.args.id),['displayed','other',null]);
});
