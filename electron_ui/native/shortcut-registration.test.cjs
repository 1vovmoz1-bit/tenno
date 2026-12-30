'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {EventEmitter}=require('node:events');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
const key=letter=>'Control+Shift+'+letter;

function profile(t){
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'tt-keys-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  return dir;
}

// Run production IPC and callbacks without starting the engine, native windows
// or registering anything with the host keyboard.
function launch(dir,blocked=[]){
  const registered=new Map(), handlers=new Map(), runs=[], messages=[];
  const win=Object.assign(new EventEmitter(),{
    isFocused:()=>true,isDestroyed:()=>false,webContents:new EventEmitter()
  });
  win.webContents.send=(channel,value)=>messages.push([channel,value]);
  const electron={
    app:{on(){},whenReady:()=>({then(){}}),commandLine:{appendSwitch(){}},getPath:()=>dir},
    protocol:{registerSchemesAsPrivileged(){}},
    ipcMain:{handle:(name,fn)=>handlers.set(name,fn)},
    globalShortcut:{
      register(k,fn){
        if(k===key('F7'))throw Error('registration failed');
        if(blocked.includes(k)||registered.has(k))return false;
        registered.set(k,fn);return true;
      },
      unregister:k=>registered.delete(k)
    }
  };
  vm.runInNewContext(source+`
    mainWindow=win;
    watchRecording(win);
    for(const [name,slot] of Object.entries(shortcuts))slot.run=()=>runs.push(name);
    registerOverlayKeys();`,{
      __dirname,win,runs,process:{platform:'win32',env:{}},
      require:name=>name==='electron'?electron:require(name)
    });
  const call=(name,value)=>handlers.get(name)({sender:win.webContents},value);
  return {call,win,runs,messages,registered,fire:k=>registered.get(k)()};
}

test('remap all four callbacks, reject conflicts, restore last working bindings on restart',t=>{
  const dir=profile(t);
  const a=launch(dir,[key('F9')]);
  for(const [id,letter] of [['overlay','O'],['guide','G'],['desk','T'],['ocr','R']]){
    assert.equal(a.call(id+'-hotkey-get').active,true);
    a.fire(key(letter));
  }
  assert.deepEqual(a.runs,['world','guide','desk','ocr']);
  assert.match(a.call('guide-hotkey-set','Shift+Ctrl+R').error,/OCR/);
  assert.match(a.call('guide-hotkey-set',key('F9')).error,/другой программой/);
  assert.match(a.call('guide-hotkey-set',key('F7')).error,/зарегистрировать/);
  a.fire(key('G'));
  assert.equal(a.runs.at(-1),'guide');
  for(const [name,letter] of [['ocr','Y'],['guide','R'],['overlay','G'],['desk','O']]){
    assert.equal(a.call(name+'-hotkey-set',key(letter)).ok,true);
  }
  assert(!a.registered.has(key('T')));
  assert(!a.call('guide-hotkey-set',key('F9')).ok);
  const b=launch(dir,[key('O')]);
  assert.match(b.call('desk-hotkey-get').error,/другой программой/);
  for(const letter of ['G','R','Y'])b.fire(key(letter));
  assert.deepEqual(b.runs,['world','guide','ocr']);
  assert(b.call('desk-hotkey-set',b.call('desk-hotkey-get').defaultKey).ok);
  b.fire(key('T'));
  assert.equal(b.runs.at(-1),'desk');
});

test('recording captures registered keys and RU physical keys, stops on Escape or blur',t=>{
  const a=launch(profile(t));
  const press=input=>a.win.webContents.emit('before-input-event',{preventDefault(){}},{type:'keyDown',...input});
  a.call('hotkey-record',true);
  for(const k of a.registered.keys())a.fire(k);
  press({code:'KeyH',key:'Р',control:true,shift:true});
  press({code:'Escape',key:'Escape'});
  assert.deepEqual(a.messages.map(x=>x[1]),[...a.registered.keys(),key('H'),null]);
  assert.deepEqual(a.runs,[]);
  a.fire(key('G'));
  a.call('hotkey-record',true);
  a.win.emit('blur');
  a.fire(key('T'));
  assert.deepEqual(a.runs,['guide','desk']);
});