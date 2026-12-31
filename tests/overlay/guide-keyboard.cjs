// After building electron_ui: node tests/overlay/guide-keyboard.cjs
// A hidden real renderer. No global hotkeys, live game, market or engine.
'use strict';
const fs=require('node:fs'),path=require('node:path');
const assert=require('node:assert/strict');
const ui=path.resolve(__dirname,'../../electron_ui');
if(!process.versions.electron){
  const dir=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'tenno-guide-keys-'));
  try{
    const exe=process.env.ELECTRON_BINARY || require(path.join(ui,'node_modules/electron'));
    const child=require('node:child_process').spawnSync(exe,['--user-data-dir='+dir,__filename],{windowsHide:true,stdio:'inherit',timeout:30000});
    if(child.error)throw child.error;
    assert.equal(child.status,0);
  }finally{fs.rmSync(dir,{recursive:true,force:true});}
  return;
}
const {app,BrowserWindow,session,ipcMain}=require('electron');
// This hidden renderer verifies keyboard/DOM behavior, not GPU pixels.
// Windows CI may have no working Viz capture surface. Keep native input but
// make scrolling instantaneous so it doesn't depend on a compositor animation.
app.disableHardwareAcceleration();
app.commandLine.appendSwitch('disable-smooth-scrolling');
app.whenReady().then(async()=>{
  session.defaultSession.webRequest.onBeforeRequest(({url},done)=>done({cancel:!url.startsWith('file:')}));
  const win=new BrowserWindow({width:700,height:350,frame:false,show:false,skipTaskbar:true,
    webPreferences:{sandbox:true,contextIsolation:true,nodeIntegration:false,backgroundThrottling:false,preload:path.join(ui,'native','guide-preload.cjs')}});
  const items=['Первый','Второй'].map((name,i)=>({category:'Primary',name,ref:'test:'+i,description:'Длинное описание.\n'.repeat(60)}));
  ipcMain.handle('guide-catalog',()=>({ok:true,data:{items,revision:'a'.repeat(32),stale:[],failed:[]}}));
  let closed=0;ipcMain.handle('guide-close',()=>{closed++;});
  const wc=win.webContents,js=code=>wc.executeJavaScript(code);
  const waitUntil=async(check)=>{
    for(let i=0;i<80;i++){
      if(await check())return;
      await new Promise(r=>setTimeout(r,25));
    }
    throw Error('Timed out waiting for guide state');
  };
  await win.loadFile(path.join(ui,'dist','game-guide.html'));
  await waitUntil(()=>js("document.querySelectorAll('#matches button').length===2"));
  wc.debugger.attach('1.3');
  await wc.debugger.sendCommand('Emulation.setFocusEmulationEnabled',{enabled:true});
  async function key(key,code,vk){
    for(const type of ['rawKeyDown','keyUp'])await wc.debugger.sendCommand('Input.dispatchKeyEvent',{type,key,code,windowsVirtualKeyCode:vk});
  }
  await js("document.querySelector('input').focus()");
  await key('Enter','Enter',13);
  await waitUntil(()=>js("document.activeElement?.matches('.details') && document.querySelector('.details').scrollHeight>document.querySelector('.details').clientHeight"));
  await key('PageDown','PageDown',34);
  await waitUntil(()=>js("document.querySelector('.details').scrollTop>0"));
  assert.equal(await js("document.querySelector('.itemhead h1').textContent"),items[0].name);
  await key('ArrowLeft','ArrowLeft',37);
  assert.equal(await js("document.activeElement.tagName"),'INPUT');
  await key('ArrowDown','ArrowDown',40);
  await waitUntil(()=>js("document.querySelector('.itemhead h1').textContent==='Второй'"));
  await key('Escape','Escape',27);
  await waitUntil(()=>closed===1);
  wc.debugger.detach();win.destroy();app.exit(0);
}).catch(error=>{console.error(error);app.exit(1);});