'use strict';
const path=require('node:path');
const {GuideWindow,guideBounds}=require('./guide-window.cjs');

// Reuse the foreground checks, cancellation and blur lifecycle of the interactive guide.
function deskBounds(game){
  if(!guideBounds(game))return null;
  const width=Math.min(728,game.width),height=Math.min(426,game.height);
  return {x:Math.round(game.x+(game.width-width)/2),y:Math.round(game.y+(game.height-height)/2),
    width:Math.round(width),height:Math.round(height)};
}

function createDesk({BrowserWindow,engine,screen,dev,onError,blocked,beforeShow,position}){
  const desk=new GuideWindow({BrowserWindow,position,preload:'desk-preload.cjs',boundsFor:deskBounds,
    foreground:async()=>{
      if(blocked())return null;
      const game=await engine.request('desk_foreground',{},3000);
      if(blocked())return null;
      if(game && desk.win)beforeShow?.();
      return game;
    },
    toDip:bounds=>screen.screenToDipRect(null,bounds),
    load:win=>dev?win.loadURL('http://127.0.0.1:5173/trade-desk.html'):
      win.loadFile(path.join(__dirname,'..','dist','trade-desk.html')),onError});
  desk.dismiss=async()=>{
    const win=desk.win;
    if(!win || !win.isFocused()){desk.close();return;}
    const source=win.getNativeWindowHandle().readUInt32LE();
    try{await engine.request('desk_restore',{source},600);}
    catch{ /* Closing must still work when the engine stops. */ }
    finally{if(desk.win===win)desk.close();}
  };
  return desk;
}

function registerDesk(ipc,desk,engine,clipboard){
  const handle=(name,action)=>ipc.handle('desk-'+name,(event,...args)=>{
    if(!desk.owns(event.sender))throw new Error('Нет доступа');
    return action(...args);
  });
  handle('view',(id,order_id,manual)=>engine.request('desk_view',{id,order_id,manual}));
  handle('refresh',async()=>{await engine.request('orders');return true;});
  handle('preview',args=>engine.request('desk_preview',args));
  handle('confirm',async ticket=>{
    const {message,mutation_confirmed,uncertain}=await engine.request('market_confirm',{ticket,confirmed:true});
    return {message,mutation_confirmed,uncertain};
  });
  handle('status',(id,status)=>engine.request('desk_status',{id,status}));
  handle('copy',text=>{
    if(typeof text!=='string'||!text.trim()||text.length>180||/[\r\n]/.test(text))
      throw new Error('Некорректный ответ');
    clipboard.writeText(text);
    return true;
  });
  handle('close',()=>desk.dismiss());
}
module.exports={createDesk,deskBounds,registerDesk};
