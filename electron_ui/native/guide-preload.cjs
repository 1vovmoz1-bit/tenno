'use strict';
const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('gameGuide',Object.freeze({
  catalog:(localOnly,revision)=>ipcRenderer.invoke('guide-catalog',localOnly===true,revision),
  relic:name=>ipcRenderer.invoke('guide-relic',name),
  close:()=>ipcRenderer.invoke('guide-close')
}));
