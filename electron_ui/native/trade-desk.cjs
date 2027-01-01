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
  desk.openInquiry=id=>{
    desk.initialInquiry=id;
    return desk.toggle();
  };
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
  // This window may only consume its own most recent successful preview.
  // A concurrent/failed preview, a second click or a reopened desk cannot reuse it.
  const reviews=new WeakMap();
  const object=(value,keys)=>{
    if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).some(k=>!keys.includes(k)))
      throw new Error('Некорректные параметры торгового стола.');
    return value;
  };
  const handle=(name,action)=>ipc.handle('desk-'+name,(event,...args)=>{
    if(!desk.owns(event.sender))throw new Error('Нет доступа');
    return action(...args);
  });
  handle('view',(id,order_id,manual)=>{
    // The hotkey belongs to the displayed banner, even if a newer row arrived.
    if(!id&&!manual&&!order_id&&desk.initialInquiry)id=desk.initialInquiry;
    desk.initialInquiry=null;
    return engine.request('desk_view',{id,order_id,manual});
  });
  handle('search',args=>{
    const {query='',category='all',offset=0,limit=8,force=false}=object(args,['query','category','offset','limit','force']);
    if('force' in args&&typeof args.force!=='boolean')throw new Error('Некорректный режим обновления WFM.');
    if(category!=='all'||!Number.isInteger(limit)||limit<1||limit>12)
      throw new Error('Некорректная страница поиска торгового стола.');
    return engine.request('market_search',{query,category,offset,limit,...(force?{force:true}:{})});
  });
  handle('book',args=>{
    const fields=['item_id','rank','charges','subtype','amber_stars','cyan_stars','force','include_stock'];
    return engine.request('market_book',{include_stock:false,...object(args,fields)});
  });
  handle('refresh',async()=>{await engine.request('orders');return true;});
  handle('preview',async args=>{
    const owner=desk.win.webContents,receipt={};
    reviews.set(owner,receipt);
    const review=await engine.request('desk_preview',args);
    if(reviews.get(owner)!==receipt||!desk.owns(owner))throw new Error('Предпросмотр уже закрыт.');
    if(typeof review?.ticket!=='string'||!review.ticket)throw new Error('Не получено подтверждение параметров.');
    receipt.ticket=review.ticket;
    return review;
  });
  handle('confirm',async ticket=>{
    const owner=desk.win.webContents;
    if(typeof ticket!=='string'||!ticket||reviews.get(owner)?.ticket!==ticket)
      throw new Error('Сначала проверь параметры в этом окне.');
    reviews.delete(owner);
    const {message,mutation_confirmed,uncertain,order_id}=await engine.request('market_confirm',{ticket,confirmed:true});
    return {message,mutation_confirmed,uncertain,...(mutation_confirmed&&order_id?{order_id}:{})};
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
