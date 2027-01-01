'use strict';
const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('tradeOverlay',Object.freeze({
  onTrade:fn=>{if(typeof fn==='function')ipcRenderer.on('trade',(_e,value)=>fn(value));},
  onRelic:fn=>{if(typeof fn==='function')ipcRenderer.on('relic-rewards',(_e,value)=>fn(value));},
  relicPainted:id=>ipcRenderer.send('relic-painted',id),
  onRelicAdvice:fn=>{if(typeof fn==='function')ipcRenderer.on('relic-advice',(_e,value)=>fn(value));},
  onRelicPrice:fn=>{if(typeof fn==='function')ipcRenderer.on('relic-price',(_e,value)=>fn(value));},
  onGameInfo:fn=>{if(typeof fn==='function')ipcRenderer.on('game-info',(_e,value)=>fn(value));}
}));
