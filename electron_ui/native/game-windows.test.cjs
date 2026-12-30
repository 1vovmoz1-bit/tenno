'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {EventEmitter}=require('node:events');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
const flush=()=>new Promise(setImmediate);

function fixture(){
  const primary={workArea:{x:0,y:0,width:1920,height:1040}};
  const secondary={workArea:{x:-2048,y:0,width:2048,height:1112}};
  const ctx={game:{x:-2400,y:100,width:1600,height:1000},windows:[],timers:new Set(),requests:[]};
  const screen={
    getPrimaryDisplay:()=>primary,getCursorScreenPoint:()=>({x:800,y:400}),getDisplayNearestPoint:()=>primary,
    screenToDipRect:(_,rect)=>Object.fromEntries(Object.entries(rect).map(([k,v])=>[k,v/1.25])),
    getDisplayMatching:rect=>rect.x===-1920?secondary:primary
  };
  class Window extends EventEmitter{
    constructor(options){
      super();ctx.windows.push(this);this.options=options;this.bounds={...options};this.webContents=new EventEmitter();
      this.webContents.send=(channel,data)=>{this.message={channel,data};};
    }
    loadFile(){return Promise.resolve();}
    setBounds(rect){Object.assign(this.bounds,rect);}
    setPosition(x,y){this.setBounds({x,y});}
    setAlwaysOnTop(){}
    setIgnoreMouseEvents(value){this.clickThrough=value;}
    showInactive(){this.visible=true;}
    isDestroyed(){return !!this.closed;}
    close(){this.closed=true;this.emit('closed');}
    async ready(){this.webContents.emit('did-finish-load');this.emit('ready-to-show');await flush();}
  }
  const electron={BrowserWindow:Window,screen,protocol:{registerSchemesAsPrivileged(){}},
    ipcMain:{handle:(_,invoke)=>{ctx.preview=invoke;}},
    app:{on(){},commandLine:{appendSwitch(){}},whenReady:()=>({then(){}})}};
  vm.createContext(Object.assign(ctx,{__dirname,process:{platform:'win32',env:{}},
    require:name=>name==='electron'?electron:require(name),
    setTimeout(fn,ms){const timer={fn,ms};ctx.timers.add(timer);return timer;},
    clearTimeout:timer=>ctx.timers.delete(timer),
    async request(cmd){
      ctx.requests.push(cmd);
      if(cmd==='world')return {};
      if(ctx.game instanceof Error)throw ctx.game;
      return ctx.game;
    }
  }));
  vm.runInContext(source+'\nengine.request=request;this.hotkey=shortcuts.world.run;',ctx);
  ctx.fire=async ms=>{
    const timer=[...ctx.timers].find(t=>t.ms===ms);
    assert.ok(timer,'No timer for '+ms+' ms');
    ctx.timers.delete(timer);timer.fn();await flush();
  };
  return ctx;
}

test('trade stays transparent and click-through on the game display, with one full timeout',async()=>{
  const ctx=fixture();
  ctx.overlayMessage({sender:'first'});
  const first=ctx.windows[0];
  ctx.overlayMessage({sender:'second'});
  const win=ctx.windows[1];
  assert.equal(first.closed,true);
  await first.ready();
  assert.ok(!first.visible&&!first.message);
  assert.equal(win.options.transparent,true);
  assert.equal(win.options.hasShadow,false);
  assert.equal(win.options.focusable,false);
  assert.equal(win.options.show,false);
  assert.equal(win.clickThrough,true);
  assert.equal(ctx.timers.size,0);
  await win.ready();
  assert.equal(win.visible,true);
  assert.equal(win.message.data.sender,'second');
  assert.deepEqual([win.bounds.x,win.bounds.y],[-464,934]);
  assert.equal(ctx.timers.size,1);
  await ctx.fire(8500);
  assert.equal(win.closed,true);
  assert.match(fs.readFileSync(path.join(__dirname,'overlay.html'),'utf8'),/border:1px solid var\(--line\)/);
});

test('missing foreground keeps trade fallback and settings preview but blocks the global world hotkey',async()=>{
  for(const game of [null,new Error('unavailable'),{x:0,y:0,width:0,height:800}]){
    const ctx=fixture();ctx.game=game;
    ctx.hotkey();await flush();
    assert.equal(ctx.windows.length,0);
    assert.deepEqual(ctx.requests,['game_bounds']);
    ctx.overlayMessage({sender:'test'});
    await ctx.windows[0].ready();
    assert.equal(ctx.windows[0].bounds.x,1456);
    const start=source.indexOf("ipcMain.handle('world-overlay-show'");
    vm.runInContext("mainWindow={webContents:{}};"+source.slice(start,source.indexOf("ipcMain.handle('game-info-show'",start)),ctx);
    assert.equal((await ctx.preview({sender:{}})).ok,false);
    assert.equal((await vm.runInContext('preview({sender:mainWindow.webContents})',ctx)).ok,true);
    await ctx.windows[1].ready();
    assert.equal(ctx.windows[1].visible,true);
    await ctx.fire(5000);
    assert.equal(ctx.windows[1].closed,true);
  }
});

test('world hotkey anchors to the 125% game client, rechecks Alt+Tab and stops watching on close',async()=>{
  const ctx=fixture();
  ctx.hotkey();await flush();
  const win=ctx.windows[0];
  assert.equal(ctx.timers.size,0);
  await win.ready();
  assert.deepEqual([win.bounds.x,win.bounds.y,win.bounds.width,win.bounds.height],[-1262,150,610,450]);
  assert.equal(win.visible,true);
  assert.equal(win.clickThrough,true);
  assert.equal(win.options.focusable,false);
  const timeout=[...ctx.timers].find(timer=>timer.ms===5000);
  ctx.game.x+=125;
  await ctx.fire(250);
  assert.equal(win.bounds.x,-1162);
  assert.ok(ctx.timers.has(timeout));
  ctx.game=null;
  await ctx.fire(250);
  assert.equal(win.closed,true);
  assert.equal(ctx.timers.size,0);

  const delayed=fixture();
  delayed.hotkey();await flush();
  delayed.game=null;
  await delayed.windows[0].ready();
  assert.equal(delayed.windows[0].closed,true);
  assert.ok(!delayed.windows[0].visible);
  assert.equal(delayed.timers.size,0);
});
