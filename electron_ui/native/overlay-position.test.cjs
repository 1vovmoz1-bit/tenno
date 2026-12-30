'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {EventEmitter}=require('node:events');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {createOverlayPosition}=require('./overlay-position.cjs');

const initial={x:300,y:150,width:728,height:426};
function fixture(t){
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'overlay-position-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const primary={id:1,scaleFactor:1,workArea:{x:0,y:30,width:1400,height:840}};
  const left={id:2,scaleFactor:1.25,workArea:{x:-1280,y:-100,width:1280,height:800}};
  const screen=new EventEmitter();
  screen.getAllDisplays=()=>[primary,left];
  screen.getDisplayMatching=()=>primary;
  screen.getCursorScreenPoint=()=>({x:-10,y:100});
  screen.getDisplayNearestPoint=p=>p.x<0?left:primary;
  function open(key){
    const position=createOverlayPosition({screen,key,dir:()=>dir});
    const win=new EventEmitter();
    win.setBounds=b=>{win.bounds=b;};
    win.isDestroyed=()=>win.destroyed;
    win.close=()=>{win.destroyed=true;win.emit('closed');};
    win.reset=position.reset;
    win.drag=async(x,y)=>{
      let blocked=false;
      const bounds={...initial,x,y};
      win.emit('will-move',{preventDefault(){blocked=true;}},bounds);
      if(!blocked)win.setBounds(bounds);
      await new Promise(setImmediate);
    };
    position.place(win,initial,assert.fail);
    return win;
  }
  return {screen,dir,left,open};
}

test('independent positions follow the monitor origin in DIP across restarts and reset',async t=>{
  const {screen,left,open}=fixture(t);
  const guide=open('guide');
  await guide.drag(-1200,0);
  guide.close();
  assert.equal(screen.listenerCount('display-removed'),0);
  const desk=open('desk');
  assert.deepEqual(desk.bounds,initial);
  screen.getCursorScreenPoint=()=>({x:10,y:100});
  await desk.drag(20,40);
  desk.close();
  left.scaleFactor=1.5;
  left.workArea={x:-1067,y:0,width:1067,height:650};
  const restarted=open('guide');
  assert.deepEqual(restarted.bounds,{...initial,x:-987,y:100});
  await restarted.drag(100,50);
  restarted.reset();
  assert.deepEqual(restarted.bounds,initial);
  restarted.close();
  assert.deepEqual(open('guide').bounds,initial);
  assert.deepEqual(open('desk').bounds,{...initial,x:20,y:40});
});

test('work area clamps both corners, refits smaller screens and recovers on unplug',async t=>{
  const {screen,left,open}=fixture(t);
  const win=open('desk');
  await win.drag(-1999,-800);
  assert.deepEqual(win.bounds,{...initial,x:-1280,y:-100});
  await win.drag(-10,900);
  assert.deepEqual(win.bounds,{...initial,x:-728,y:274});
  left.workArea={x:-600,y:30,width:600,height:400};
  screen.emit('display-metrics-changed');
  assert.deepEqual(win.bounds,left.workArea);
  const pending=win.drag(-1999,-800);
  screen.getAllDisplays=()=>[];
  screen.emit('display-removed');
  await pending;
  assert.deepEqual(win.bounds,initial);
  win.close();
  assert.deepEqual(open('desk').bounds,initial);
});

test('invalid saved coordinates never reach BrowserWindow',t=>{
  const {dir,open}=fixture(t);
  for(const text of ['{','{"displayId":2,"x":"10","y":12}']){
    fs.writeFileSync(path.join(dir,'guide-position.json'),text);
    const win=open('guide');
    assert.deepEqual(win.bounds,initial);
    win.close();
  }
});
