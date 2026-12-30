'use strict';
const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('gameGuide',Object.freeze({
  onRefresh:callback=>{
    const handler=()=>callback();
    ipcRenderer.on('guide-refresh',handler);
    return ()=>ipcRenderer.removeListener('guide-refresh',handler);
  },
  catalog:(localOnly,revision)=>ipcRenderer.invoke('guide-catalog',localOnly===true,revision),
  relic:name=>ipcRenderer.invoke('guide-relic',name),
  close:()=>ipcRenderer.invoke('guide-close')
}));
