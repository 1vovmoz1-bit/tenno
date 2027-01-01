'use strict';
const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('tradeDesk',Object.freeze({
  view:(id,order_id,manual)=>ipcRenderer.invoke('desk-view',id,order_id,manual),
  audio:args=>ipcRenderer.invoke('desk-audio',args),
  search:args=>ipcRenderer.invoke('desk-search',args),
  book:args=>ipcRenderer.invoke('desk-book',args),
  refresh:()=>ipcRenderer.invoke('desk-refresh'),
  preview:args=>ipcRenderer.invoke('desk-preview',args),
  confirm:ticket=>ipcRenderer.invoke('desk-confirm',ticket),
  status:(id,status)=>ipcRenderer.invoke('desk-status',id,status),
  copy:text=>ipcRenderer.invoke('desk-copy',text),
  close:()=>ipcRenderer.invoke('desk-close'),
  onChange:fn=>{
    const listener=(_,event,id)=>fn(event,id);
    ipcRenderer.on('desk-change',listener);
    return ()=>ipcRenderer.removeListener('desk-change',listener);
  }
}));
