'use strict';
const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('tradeOverlay',Object.freeze({
  onTrade:fn=>{if(typeof fn==='function')ipcRenderer.on('trade',(_e,value)=>fn(value));}
}));
