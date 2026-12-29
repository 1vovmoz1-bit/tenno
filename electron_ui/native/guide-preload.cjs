'use strict';
const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('gameGuide',Object.freeze({
  catalog:localOnly=>ipcRenderer.invoke('guide-catalog',localOnly===true),
  close:()=>ipcRenderer.invoke('guide-close')
}));
