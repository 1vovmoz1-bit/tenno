'use strict';
const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('tradeDesk',Object.freeze({
  view:id=>ipcRenderer.invoke('desk-view',id),
  status:(id,status)=>ipcRenderer.invoke('desk-status',id,status),
  copy:text=>ipcRenderer.invoke('desk-copy',text),
  close:()=>ipcRenderer.invoke('desk-close'),
  onChange:fn=>{
    const listener=()=>fn();
    ipcRenderer.on('desk-change',listener);
    return ()=>ipcRenderer.removeListener('desk-change',listener);
  }
}));
