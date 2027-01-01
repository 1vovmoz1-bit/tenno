'use strict';
const {contextBridge,ipcRenderer}=require('electron');
const listen=(channel,callback)=>{
  if(typeof callback!=='function')return ()=>{};
  const handler=(_event,value)=>callback(value);
  ipcRenderer.on(channel,handler);
  return ()=>ipcRenderer.removeListener(channel,handler);
};
contextBridge.exposeInMainWorld('tenno',Object.freeze({
  arsenyxBuild:slug=>ipcRenderer.invoke('arsenyx-public',slug),
  health:()=>ipcRenderer.invoke('health'),
  test:()=>ipcRenderer.invoke('test-notification'),
  call:(command,args={})=>ipcRenderer.invoke('api-call',command,args),
  gameSource:enabled=>ipcRenderer.invoke('game-source',enabled),
  rivenImage:pair=>ipcRenderer.invoke('riven-image',pair),
  chooseInventory:()=>ipcRenderer.invoke('choose-inventory'),
  login:()=>ipcRenderer.invoke('login-market'),
  logout:()=>ipcRenderer.invoke('logout-market'),
  diagnosticsCopy:()=>ipcRenderer.invoke('diagnostics-copy'),
  diagnosticsSave:()=>ipcRenderer.invoke('diagnostics-save'),
  diagnosticsOpen:()=>ipcRenderer.invoke('diagnostics-open'),
  showGameInfo:data=>ipcRenderer.invoke('game-info-show',data),
  closeGameInfo:()=>ipcRenderer.invoke('game-info-close'),
  resetOverlayPosition:name=>ipcRenderer.invoke('overlay-position-reset',name),
  recordHotkey:enabled=>ipcRenderer.invoke('hotkey-record',enabled),
  onHotkeyCandidate:callback=>listen('hotkey-candidate',callback),
  ocrHotkeyGet:()=>ipcRenderer.invoke('ocr-hotkey-get'),
  ocrHotkeySet:hotkey=>ipcRenderer.invoke('ocr-hotkey-set',hotkey),
  overlayHotkeyGet:()=>ipcRenderer.invoke('overlay-hotkey-get'),
  overlayHotkeySet:hotkey=>ipcRenderer.invoke('overlay-hotkey-set',hotkey),
  deskHotkeyGet:()=>ipcRenderer.invoke('desk-hotkey-get'),
  deskHotkeySet:hotkey=>ipcRenderer.invoke('desk-hotkey-set',hotkey),
  guideHotkeyGet:()=>ipcRenderer.invoke('guide-hotkey-get'),
  guideHotkeySet:hotkey=>ipcRenderer.invoke('guide-hotkey-set',hotkey),
  showWorldOverlay:()=>ipcRenderer.invoke('world-overlay-show'),
  onTrade:callback=>listen('trade',callback),
  onHealth:callback=>listen('health',callback),
  relicAdvice:(id,rows)=>ipcRenderer.send('relic-advice',id,rows),
  onBackend:callback=>listen('backend',callback),
  onNotice:callback=>listen('notice',callback),
  onNativeWheel:callback=>listen('tenno-native-wheel',callback),
}));
