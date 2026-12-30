'use strict';
const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('tradeDesk',Object.freeze({
  view:(id,order_id,manual)=>ipcRenderer.invoke('desk-view',id,order_id,manual),
  audio:args=>ipcRenderer.invoke('desk-audio',args),
  refresh:()=>ipcRenderer.invoke('desk-refresh'),
  preview:args=>ipcRenderer.invoke('desk-preview',args),
  confirm:ticket=>ipcRenderer.invoke('desk-confirm',ticket),
  status:(id,status)=>ipcRenderer.invoke('desk-status',id,status),
  copy:text=>ipcRenderer.invoke('desk-copy',text),
  close:()=>ipcRenderer.invoke('desk-close'),
  onChange:fn=>{
    const listener=(_,event)=>fn(event);
    ipcRenderer.on('desk-change',listener);
    return ()=>ipcRenderer.removeListener('desk-change',listener);
  }
}));
