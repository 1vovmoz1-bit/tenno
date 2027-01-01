'use strict';
const {app,BrowserWindow,ipcMain,screen,dialog,session,shell,Menu,protocol,net,globalShortcut} = require('electron');
const path=require('node:path');
const {createDesk,registerDesk}=require('./trade-desk.cjs');
const {tradeSoundPath,playTradeAudio}=require('./trade-notification.cjs');
const {createTradeAudio,createTradeDelivery,chooseTradeWave}=require('./trade-audio.cjs');
const {currencyIconUrls}=require('./relic-currency-assets.cjs');
const {relicLayout,relicSession}=require('./relic-layout.cjs');
const rewardSession=relicSession();
const {gameInfoPayload}=require('./game-info-payload.cjs');
const {GuideWindow,createGuideReader,readGuideRelic}=require('./guide-window.cjs');
const {DEFAULT,GUIDE_DEFAULT,DESK_DEFAULT,OCR_DEFAULT,rebindHotkey,loadHotkey,saveHotkey,safeWorldOverlay}=require('./world-overlay-utils.cjs');
const {PythonEngine}=require('./backend.cjs');
const {forwardApiCall}=require('./api-commands.cjs');
const {WFM_PARTITION,isTrustedLoginUrl,isWfmCookie,readWfmCookies,WfmAuthSession}=require('./wfm-auth.cjs');
const {loadMarketLoginPage}=require('./login-entry.cjs');
const {cachedImage,transientImage,pruneImageCache,makeImageRequestGate,MAX_MAIN_CACHE_BYTES,MAX_DATABASE_CACHE_BYTES}=require('./image-cache.cjs');
const {nativeHostPath,availableNativeHost,runNativeHost}=require('./webview2-login.cjs');
const fs=require('node:fs');
const {clipboard}=require('electron');
const diag=require('./worldstate-logs.cjs');
const DEV_WINDOW_ICON=path.join(__dirname,'..','build','tenno_trade.ico');
protocol.registerSchemesAsPrivileged([{scheme:'tenno-image',privileges:{standard:true,secure:true,supportFetchAPI:true}}]);
let mainWindow, overlay, overlayTimer, relicOverlay, relicOverlayTimer, relicOverlayState, gameInfoOverlay, gameInfoTimer, loginWindow, authSession, loginTimer, lastMarketState;
let legacyProbePromise=null, nativeLoginPromise=null, nativeController=null, nativeGeneration=0, nativeConnected=false;
let relicHotkeyBusy=false;
let gameInfoGeneration=0,gameInfoPendingAuto=false;
let tradeAudio,tradeSoundActive=false;
const tradeDelivery=createTradeDelivery();
let worldOverlayWindow=null,worldOverlayTimer=null,worldFocusTimer=null,worldOverlayBusy=false;
let lastWorldState=null,lastWorldReceived=0;
const legacyProfileBlock=()=>path.join(app.getPath('userData'),'legacy-webview2-logout.flag');
function legacyAllowed(){return !fs.existsSync(legacyProfileBlock());}
function setLegacyBlocked(block){
  try{
    if(block){fs.mkdirSync(path.dirname(legacyProfileBlock()),{recursive:true});fs.writeFileSync(legacyProfileBlock(),'1');}
    else fs.rmSync(legacyProfileBlock(),{force:true});
  }catch{emit('notice','Не удалось сохранить состояние выхода WFM. Проверь права на профиль приложения.');}
}
const legacyHost=()=>nativeHostPath({packaged:app.isPackaged,resourcesPath:process.resourcesPath});
async function nativeVerify(token,generation){
  const state=await engine.request('login',{token},45000);
  if(generation!==nativeGeneration){
    await engine.request('logout',{},12000).catch(()=>{});
    throw new Error('Вход отменён');
  }
  if(!state?.connected)throw new Error('WFM не подтвердил аккаунт');
  return state;
}
function nativeResult(result,{explicit=false}={}){
  if(result.kind==='connected' && result.state){
    nativeConnected=true;
    setLegacyBlocked(false);
    emit('backend',{event:'ready',value:result.state});
    if(explicit)emit('backend',{event:'auth_success',value:'WFM подключён через WebView2: '+(result.state.username||'аккаунт подтверждён')});
    return true;
  }
  return false;
}
async function restoreLegacySession(){
  if(!legacyAllowed()||nativeConnected||!engine.ready)return {kind:'skipped'};
  const file=legacyHost();
  if(!availableNativeHost(file))return {kind:'unavailable'};
  if(legacyProbePromise)return legacyProbePromise;
  const generation=nativeGeneration;
  const controller=new AbortController();nativeController=controller;
  legacyProbePromise=runNativeHost({file,mode:'probe',signal:controller.signal,
    verify:token=>nativeVerify(token,generation),timeoutMs:31000});
  try{
    const result=await legacyProbePromise;
    if(generation===nativeGeneration)nativeResult(result);
    return result;
  }finally{legacyProbePromise=null;if(nativeController===controller)nativeController=null;}
}
async function loginViaLegacyWebView2(){
  if(nativeLoginPromise)return {opened:true};
  const file=legacyHost();
  if(!availableNativeHost(file))return {opened:false,unavailable:true};
  const generation=nativeGeneration;
  const controller=new AbortController();nativeController=controller;
  nativeLoginPromise=runNativeHost({file,mode:'login',signal:controller.signal,
    verify:token=>nativeVerify(token,generation),timeoutMs:220000});
  nativeLoginPromise.then(result=>{
    if(generation!==nativeGeneration)return;
    if(nativeResult(result,{explicit:true}))return;
    if(result.kind==='error'||result.kind==='unavailable'){
      emit('notice','WebView2 не запустился. Открою резервное окно авторизации Electron.');
      setTimeout(()=>{if(generation===nativeGeneration)void marketLogin(true).catch(()=>{});},250);
    }else if(result.kind==='timeout'){
      emit('notice','Время ожидания WebView2 истекло. Нажми WFM ВХОД для повтора.');
    }
  }).finally(()=>{nativeLoginPromise=null;if(nativeController===controller)nativeController=null;});
  return {opened:true,native:true};
}

let logHealth={state:'Ожидание EE.log'};
const engine=new PythonEngine({binary:app.isPackaged?path.join(process.resourcesPath,'tenno_engine','tenno_engine.exe'):null});
const readGuide=createGuideReader(engine);
function emit(channel,payload){
  if(channel==='backend'&&payload?.event==='auth_success'){
    desk.initialInquiry=null;desk.close();hideTradeOverlay();
  }
  if(mainWindow&&!mainWindow.isDestroyed())mainWindow.webContents.send(channel,payload);}
async function activeGameBounds(){
  try{
    const client=await engine.request('game_bounds',{},1000);
    if(!client)return null;
    const bounds=screen.screenToDipRect(null,client);
    if(['x','y','width','height'].every(key=>Number.isFinite(bounds[key])) &&
        bounds.width>0 && bounds.height>0)return bounds;
  }catch{ /* A stopped engine or closed game has no verified foreground. */ }
  return null;
}
function hideTradeOverlay(){
  if(overlayTimer){clearTimeout(overlayTimer);overlayTimer=null;}
  const win=overlay;overlay=null;
  if(win&&!win.isDestroyed())win.close();
}
function overlayMessage(payload){
  try{
    hideTradeOverlay();
    const win=new BrowserWindow({width:444,height:150,show:false,transparent:true,hasShadow:false,
      backgroundColor:'#00000000',
      frame:false,resizable:false,skipTaskbar:true,alwaysOnTop:true,focusable:false,
      webPreferences:{sandbox:true,nodeIntegration:false,contextIsolation:true,preload:path.join(__dirname,'overlay-preload.cjs')}});
    overlay=win;
    if(!payload.test)win.inquiryId=payload.id;
    win.setIgnoreMouseEvents(true,{forward:true});
    win.setAlwaysOnTop(true,'screen-saver');
    win.webContents.once('did-finish-load',()=>{
      // One visual banner and one WAV. Ignore late events from replaced windows.
      if(overlay!==win||win.isDestroyed())return;
      win.webContents.send('trade',{...payload,currencyIcons:currencyIconUrls(__dirname,app.isPackaged)});
    });
    win.once('ready-to-show',async()=>{
      if(overlay!==win||win.isDestroyed())return;
      const game=await activeGameBounds();
      if(overlay!==win||win.isDestroyed())return;
      try{
        const dims=(game?screen.getDisplayMatching(game):screen.getPrimaryDisplay()).workArea;
        win.setPosition(dims.x+dims.width-464,dims.y+dims.height-178);
        win.showInactive();
        overlayTimer=setTimeout(()=>{if(overlay===win)hideTradeOverlay();},8500);
      }catch(err){hideTradeOverlay();emit('health',{state:'Ошибка баннера: '+err.message});}
    });
    win.loadFile(path.join(__dirname,'overlay.html')).catch(err=>{
      if(overlay!==win)return;
      hideTradeOverlay();
      diag.append('trade_audio',{result:'failed',error_type:'overlay_load'});
      emit('notice','Не удалось открыть торговое уведомление: '+err.message);
    });
  }catch(err){hideTradeOverlay();emit('health',{state:'Ошибка баннера: '+err.message});}
}
function hideGameInfoOverlay(){
  gameInfoGeneration++;
  gameInfoPendingAuto=false;
  if(gameInfoTimer){clearTimeout(gameInfoTimer);gameInfoTimer=null;}
  const win=gameInfoOverlay;gameInfoOverlay=null;
  if(win&&!win.isDestroyed())win.close();
}
async function showGameInfoOverlay(input,{automatic=false}={}){
  if(desk.win||desk.opening)return {ok:false,error:'Открыт торговый стол'};
  const safe=gameInfoPayload(input);
  // Renderer requests are resource previews only. Automatic tips require a
  // backend event and the verified foreground client, never the mouse monitor.
  if(!safe||(automatic?safe.kind!=='selection':safe.kind!=='resource'))
    return {ok:false,error:'Недопустимые данные справки'};
  const blocked=()=>automatic&&(relicOverlay||desk.win||desk.opening||guide.win||guide.opening||worldOverlayWindow);
  if(blocked()||(automatic&&gameInfoOverlay&&!gameInfoOverlay.gameTip))return {ok:false};
  hideGameInfoOverlay();
  const generation=gameInfoGeneration;
  gameInfoPendingAuto=automatic;
  try{
    const bounds=automatic?await activeGameBounds():screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea;
    if(generation!==gameInfoGeneration)return {ok:false};
    if(!bounds||bounds.width<=48||bounds.height<=48||blocked()){
      hideGameInfoOverlay();return {ok:false};
    }
    const width=Math.min(470,bounds.width-24),height=Math.min(280,bounds.height-24);
    const win=new BrowserWindow({
      x:bounds.x+bounds.width-width-20,y:bounds.y+Math.min(90,Math.max(0,bounds.height-height)),width,height,
      frame:false,transparent:true,resizable:false,show:false,skipTaskbar:true,
      focusable:false,alwaysOnTop:true,hasShadow:false,
      webPreferences:{sandbox:true,nodeIntegration:false,contextIsolation:true,
        preload:path.join(__dirname,'overlay-preload.cjs')}
    });
    gameInfoOverlay=win;
    gameInfoPendingAuto=false;
    win.gameTip=automatic;
    win.setIgnoreMouseEvents(true,{forward:true});
    win.setAlwaysOnTop(true,'screen-saver');
    win.webContents.once('did-finish-load',()=>{
      if(gameInfoOverlay===win&&!win.isDestroyed())win.webContents.send('game-info',{
        ...safe,currencyIcons:currencyIconUrls(__dirname,app.isPackaged)});
    });
    win.once('ready-to-show',async()=>{
      const current=automatic?await activeGameBounds():bounds;
      if(generation!==gameInfoGeneration||gameInfoOverlay!==win||win.isDestroyed())return;
      if(!current||blocked()||Object.keys(bounds).some(k=>bounds[k]!==current[k])){
        hideGameInfoOverlay();return;
      }
      win.showInactive();
      gameInfoTimer=setTimeout(()=>{if(gameInfoOverlay===win)hideGameInfoOverlay();},5000);
    });
    void win.loadFile(path.join(__dirname,'game-info-overlay.html')).catch(err=>{
      emit('notice','Не удалось открыть оверлей: '+err.message);
      if(gameInfoOverlay===win)hideGameInfoOverlay();
    });
    return {ok:true};
  }catch(err){
    if(generation===gameInfoGeneration)hideGameInfoOverlay();
    return {ok:false,error:String(err.message||err).slice(0,120)};
  }
}
function hideWorldOverlay(){
  if(worldOverlayTimer){clearTimeout(worldOverlayTimer);worldOverlayTimer=null;}
  if(worldFocusTimer){clearTimeout(worldFocusTimer);worldFocusTimer=null;}
  const win=worldOverlayWindow;worldOverlayWindow=null;
  if(win&&!win.isDestroyed())win.close();
}
function worldPosition(bounds){
  if(!bounds||bounds.width<=22||bounds.height<=22)return null;
  const width=Math.min(610,bounds.width-22),height=Math.min(450,bounds.height-22);
  return {x:bounds.x+bounds.width-width-12,y:bounds.y+Math.min(70,bounds.height-height),width,height};
}
async function triggerWorldOverlay({preview=false}={}){
  if(desk.win||desk.opening)return {ok:false,error:'Открыт торговый стол'};
  if(worldOverlayBusy)return {ok:false,error:'События уже загружаются'};
  worldOverlayBusy=true;
  try{
    let position=worldPosition(preview?screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea:
      await activeGameBounds());
    if(!position)return {ok:false,error:'Warframe не активен'};
    // Worldstate is refreshed by the app already. Reuse that verified snapshot
    // on a hotkey, instead of delaying the game overlay behind an HTTP request.
    let reply={ok:false,data:null};
    if(lastWorldState && Date.now()-lastWorldReceived<120000){
      reply={ok:true,data:lastWorldState};
    }else{
      try{reply=await forwardApiCall(engine,'world',{});}
      catch(err){diag.append('world_overlay',{result:'unavailable',error_type:String(err?.name||'Error').slice(0,35)});}
      if(reply.ok){lastWorldState=reply.data;lastWorldReceived=Date.now();}
    }
    hideWorldOverlay();
    const win=new BrowserWindow({
      ...position,frame:false,transparent:true,show:false,focusable:false,
      resizable:false,skipTaskbar:true,alwaysOnTop:true,hasShadow:false,
      webPreferences:{sandbox:true,nodeIntegration:false,contextIsolation:true,
        preload:path.join(__dirname,'overlay-preload.cjs')}
    });
    worldOverlayWindow=win;
    win.setIgnoreMouseEvents(true,{forward:true});
    win.setAlwaysOnTop(true,'screen-saver');
    win.webContents.once('did-finish-load',()=>{
      if(worldOverlayWindow===win&&!win.isDestroyed())
        win.webContents.send('game-info',{kind:'world',...safeWorldOverlay(reply.ok?reply.data:{})});
    });
    // Recheck after network/renderer delays and while visible. This window
    // never takes focus itself, so its blur event cannot detect Alt+Tab.
    async function updateVisibility(){
      const current=preview?position:worldPosition(await activeGameBounds());
      if(worldOverlayWindow!==win||win.isDestroyed())return;
      if(!current){hideWorldOverlay();return;}
      try{
        if(Object.keys(current).some(key=>current[key]!==position[key])){
          win.setBounds(current);
          position=current;
        }
        if(!worldOverlayTimer){
          win.showInactive();
          // Exactly five seconds from actual visibility, not from file loading.
          worldOverlayTimer=setTimeout(()=>{if(worldOverlayWindow===win)hideWorldOverlay();},5000);
        }
        if(!preview)worldFocusTimer=setTimeout(updateVisibility,250);
      }catch(err){
        hideWorldOverlay();
        diag.append('world_overlay',{result:'failed',error_type:String(err?.name||'Error').slice(0,40)});
      }
    }
    win.once('ready-to-show',updateVisibility);
    void win.loadFile(path.join(__dirname,'world-overlay.html')).catch(err=>{
      diag.append('world_overlay',{result:'failed',reason:String(err?.name||'Error').slice(0,40)});
      if(worldOverlayWindow===win)hideWorldOverlay();
    });
    return {ok:true,hotkey:shortcuts.world.key,source:reply.ok?'live':'unavailable'};
  }catch(err){
    hideWorldOverlay();
    return {ok:false,error:'Не удалось открыть оверлей циклов'};
  }finally{worldOverlayBusy=false;}
}
const {createOverlayPosition}=require('./overlay-position.cjs');
const positionFor=key=>createOverlayPosition({screen,dir:()=>app.getPath('userData'),key});
const guide=new GuideWindow({BrowserWindow,position:positionFor('guide'),
  foreground:()=>engine.request('game_bounds',{},3000),
  toDip:bounds=>screen.screenToDipRect(null,bounds),
  load:win=>!app.isPackaged && process.env.TENNO_VITE_DEV_SERVER==='http://127.0.0.1:5173'
    ? win.loadURL('http://127.0.0.1:5173/game-guide.html')
    : win.loadFile(path.join(__dirname,'..','dist','game-guide.html')),
  openLink:url=>shell.openExternal(url),
  onError:error=>emit('notice','Справочник: '+error.message)
});
const desk=createDesk({BrowserWindow,engine,screen,position:positionFor('desk'),
  dev:!app.isPackaged && process.env.TENNO_VITE_DEV_SERVER==='http://127.0.0.1:5173',
  beforeShow:()=>{
    hideWorldOverlay();
    hideGameInfoOverlay();
    hideTradeOverlay();
  },
  blocked:()=>!!(guide.opening||guide.win||relicOverlay||relicHotkeyBusy||worldOverlayBusy),
  onError:error=>emit('notice','Торговый стол: '+error.message)
});
function toggleDesk(){
  if(desk.win)void desk.dismiss();
  else void desk.openInquiry(overlay?.inquiryId);
}
function toggleGuide(){
  if(!desk.win && !desk.opening)void guide.toggle();
}
function triggerOcr(){
  if(relicHotkeyBusy||desk.win||desk.opening)return;
  relicHotkeyBusy=true;
  void forwardApiCall(engine,'relic_scan',{game_only:true})
    .then(result=>{
      if(!result.ok)emit('notice','Сканирование реликвий: '+result.error);
    })
    .finally(()=>{relicHotkeyBusy=false;});
}
let recording=false;
const shortcuts={
  world:{key:DEFAULT,kind:false,run:()=>void triggerWorldOverlay(),label:'циклов'},
  guide:{key:GUIDE_DEFAULT,kind:true,run:toggleGuide,label:'справочника'},
  desk:{key:DESK_DEFAULT,kind:'desk',run:toggleDesk,label:'торгового стола'},
  ocr:{key:OCR_DEFAULT,kind:'ocr',run:triggerOcr,label:'OCR наград'}
};
function captureShortcut(value){
  if(!recording)return false;
  if(mainWindow?.isFocused())mainWindow.webContents.send('hotkey-candidate',value);
  return true;
}
function watchRecording(win){
  const stop=()=>{recording=false;};
  win.on('blur',stop);
  win.on('closed',stop);
  win.webContents.on('did-start-loading',stop);
  win.webContents.on('render-process-gone',stop);
  win.webContents.on('before-input-event',(event,input)=>{
    if(!recording || input.type!=='keyDown' || !win.isFocused())return;
    if(['Control','Shift','Alt','Meta','Tab','Enter',' '].includes(input.key))return;
    event.preventDefault();
    if(input.isAutoRepeat)return;
    if(input.key==='Escape'){captureShortcut(null);stop();return;}
    const match=/^(?:Key([A-Z])|(F[1-9]|F1[0-2]))$/.exec(input.code);
    captureShortcut(input.control && input.shift && !input.meta && match
      ? 'Control+'+(input.alt?'Alt+':'')+'Shift+'+(match[1]||match[2]) : '');
  });
}
function setOverlayKey(value,name,startup=false){
  const slot=shortcuts[name];
  const other=Object.values(shortcuts).filter(s=>s!==slot && (!startup||s.active));
  const reply=rebindHotkey({
    value,old:slot.key,other,active:slot.active,
    // Keep ownership during recording. Windows routes registered keys here
    // instead of delivering them to the focused renderer.
    register:key=>globalShortcut.register(key,()=>{if(!captureShortcut(key))slot.run();}),
    save:key=>{if(!startup)saveHotkey(app.getPath('userData'),key,slot.kind);},
    unregister:key=>globalShortcut.unregister(key)
  });
  if(reply.ok){slot.key=reply.hotkey;slot.active=true;slot.error='';}
  return reply;
}
function registerOverlayKeys(){
  ipcMain.handle('overlay-position-reset',(event,name)=>{
    if(event.sender!==mainWindow?.webContents || !['guide','desk'].includes(name))return {ok:false,error:'Нет доступа'};
    try{
      (name==='guide'?guide:desk).position.reset();
      return {ok:true};
    }catch{return {ok:false,error:'Не удалось сбросить позицию окна'};}
  });
  ipcMain.handle('hotkey-record',(event,enabled)=>{
    if(event.sender!==mainWindow?.webContents)return false;
    recording=enabled===true && mainWindow.isFocused();
    return recording;
  });
  for(const [name,slot] of Object.entries(shortcuts)){
    slot.defaultKey=slot.key;
    if(process.platform==='win32'){
      slot.key=loadHotkey(app.getPath('userData'),slot.kind);
      const reply=setOverlayKey(slot.key,name,true);
      if(!reply.ok){slot.error=reply.error;emit('notice',slot.error);}
    }
    const prefix=name==='world'?'overlay':name;
    ipcMain.handle(prefix+'-hotkey-get',()=>({ok:true,hotkey:slot.key,active:!!slot.active,
      defaultKey:slot.defaultKey,error:slot.error}));
    ipcMain.handle(prefix+'-hotkey-set',(event,value)=>event.sender===mainWindow?.webContents?
      setOverlayKey(value,name):{ok:false,error:'Нет доступа'});
  }
}
// A separate click-through overlay: relic results must never replace WFM notifications.
function hideRelicOverlay(){
  rewardSession.close();
  if(relicOverlayTimer){clearTimeout(relicOverlayTimer);relicOverlayTimer=null;}
  const win=relicOverlay;
  relicOverlay=null;
  relicOverlayState=null;
  if(win && !win.isDestroyed())win.close();
}
function showRelicOverlay(payload){
  try{
    const layout=relicLayout(payload.geometry, rect=>screen.screenToDipRect(null,rect));
    if(!layout || !rewardSession.accept(payload))return;
    const state={...payload,placement:layout.cards,matches:Array.isArray(payload.matches)?payload.matches.map(item=>({...item})):[],
      currencyIcons:currencyIconUrls(__dirname,app.isPackaged)};
    // The pending event creates the window once. Send OCR results to the SAME
    // window to prevent flashes and delayed "ready-to-show" races.
    if(relicOverlay && !relicOverlay.isDestroyed()){
      relicOverlayState=state;
      relicOverlay.setBounds(layout.bounds);
      if(!relicOverlay.webContents.isLoading())relicOverlay.webContents.send('relic-rewards',state);
      if(relicOverlayTimer)clearTimeout(relicOverlayTimer);
      const current=relicOverlay;
      relicOverlayTimer=setTimeout(()=>{if(relicOverlay===current)hideRelicOverlay();},12500);
      return;
    }
    relicOverlayState=state;
    const win=new BrowserWindow({
      ...layout.bounds,
      frame:false,transparent:true,resizable:false,skipTaskbar:true,
      alwaysOnTop:true,focusable:false,show:false,hasShadow:false,
      webPreferences:{sandbox:true,nodeIntegration:false,contextIsolation:true,
        preload:path.join(__dirname,'overlay-preload.cjs')}
    });
    relicOverlay=win;
    relicOverlayState=state;
    win.setIgnoreMouseEvents(true,{forward:true});
    win.setAlwaysOnTop(true,'screen-saver');
    win.once('ready-to-show',()=>{if(relicOverlay===win && !win.isDestroyed())win.showInactive();});
    win.webContents.once('did-finish-load',()=>{
      if(!win.isDestroyed() && relicOverlay===win)win.webContents.send('relic-rewards',relicOverlayState||state);
    });
    win.loadFile(path.join(__dirname,'relic-overlay.html')).catch(err=>{
      if(relicOverlay===win)hideRelicOverlay();
      emit('notice','Оверлей реликвий: '+err.message);
    });
    if(relicOverlayTimer)clearTimeout(relicOverlayTimer);
    // Safety timeout only. Automatic scans normally close when the selection
    // screen disappears, before the next relic-choice page is visible.
    relicOverlayTimer=setTimeout(()=>{if(relicOverlay===win)hideRelicOverlay();},12500);
  }catch(err){emit('health',{state:'Оверлей реликвий: '+err.message});}
}
async function playTradeSound({custom,volume},preview=false,pending=''){
  if(!volume)return;
  // Incoming whispers and the manual preview share a single native player.
  if(tradeSoundActive){
    diag.append('trade_audio',{result:'skipped_while_playing'});
    if(preview)throw new Error('Дождись окончания звука.');
    return;
  }
  tradeSoundActive=true;
  const audioPath=custom?(pending||tradeAudio.file()):tradeSoundPath(__dirname,app.isPackaged);
  try{
    await playTradeAudio(audioPath,{volume,custom});
    diag.append('trade_audio',{result:'completed',file_exists:true});
  }catch(err){
    diag.append('trade_audio',{result:'failed',error_type:String(err?.code||err?.message||'Error').slice(0,75),
      file_exists:fs.existsSync(audioPath)});
    throw new Error('Windows не воспроизвёл уведомление. Открой диагностику для причины.');
  }finally{tradeSoundActive=false;}
}
function alertTrade(payload,isTest=false){
  const settings=tradeAudio.get();
  const delivery=tradeDelivery(payload.id,settings.mode,isTest);
  if(!delivery)return;
  const title=isTest?'Проверка TENNO TRADE':'Торговое сообщение WFM';
  const body=isTest?'Проверка звука и уведомления':`${payload.sender}: ${payload.item?payload.item+(payload.price?' · '+payload.price+' пл.':''):'Новое торговое обращение'}`;
  const message={...payload,title,body,test:isTest,banner:delivery.banner,
    deskKey:shortcuts.desk.active?shortcuts.desk.key.replace('Control','Ctrl'):''};
  // Always refresh the journal, including in silent mode.
  emit('trade',message);
  if(delivery.banner&&!desk.win)overlayMessage(message);
  if(delivery.sound)void playTradeSound(settings).catch(err=>emit('notice',err.message));
  return true;
}
function openWindow(){
  mainWindow=new BrowserWindow({width:1480,height:890,minWidth:1080,minHeight:680,
    backgroundColor:'#0b171b',title:'TENNO TRADE — Desktop',autoHideMenuBar:true,
    icon:app.isPackaged?undefined:DEV_WINDOW_ICON,
    // Native caption hit targets keep Windows resize, system menu and Snap behavior.
    titleBarStyle:'hidden',
    titleBarOverlay:{color:'#0b171b',symbolColor:'#d1dad7',height:38},
    webPreferences:{preload:path.join(__dirname,'preload.cjs'),contextIsolation:true,nodeIntegration:false,sandbox:true}});
  watchRecording(mainWindow);
  // Temporary diagnostic: count wheel events seen by Chromium/Electron.
  let nativeWheelCount = 0;
  mainWindow.webContents.on('input-event', (_event, input) => {
    if (input?.type !== 'mouseWheel') return;
    nativeWheelCount++;
    // No raw logs or user input payloads are persisted.
    mainWindow.webContents.send('tenno-native-wheel', {count:nativeWheelCount});
  });
  // Hot reload is strictly opt-in for local development. Packaged builds
  // always use bundled dist/index.html; never expose the dev server in release.
  if(!app.isPackaged && process.env.TENNO_VITE_DEV_SERVER==='http://127.0.0.1:5173'){
    mainWindow.loadURL('http://127.0.0.1:5173').catch(error=>emit('notice','Локальный Vite недоступен: '+error.message));
  }else{
    mainWindow.loadFile(path.join(__dirname,'..','dist','index.html'));
  }
  mainWindow.webContents.setWindowOpenHandler(({url})=>{
    try{const parsed=new URL(url);if(parsed.protocol==='https:' && (parsed.hostname==='warframe.market'||parsed.hostname==='wiki.warframe.com'||parsed.hostname.endsWith('.warframestat.us'))){shell.openExternal(url);} }catch{}
    return {action:'deny'};
  });
  mainWindow.webContents.once('did-finish-load',()=>{
    emit('health',logHealth);
    engine.request('status').then(state=>emit('backend',{event:'ready',value:state})).catch(err=>emit('notice',err.message));
  });
}

// Reuse the website's own session securely in Electron's OS-managed persistent
// cookie store. Never write JWT/passwords to a TENNO TRADE file or renderer.
function initMarketAuth(){
  const ses=session.fromPartition(WFM_PARTITION);
  authSession=new WfmAuthSession({
    readCookies:()=>readWfmCookies(ses.cookies),
    verify:token=>engine.request('login',{token},45000)
  });
  // Continue tracking signed-in cookie rotations after the login window closes.
  // Only a WFM JWT triggers this check; no polling or credential copying.
  ses.cookies.on('changed',(_event,cookie)=>{
    if(isWfmCookie(cookie))scheduleMarketCheck();
  });
  return ses;
}
async function checkMarketSession({force=false,announce=false}={}){
  if(!authSession||!engine.proc||!engine.proc.stdin.writable)return {kind:'unavailable'};
  const result=await authSession.connect({force});
  if(result.kind==='connected' && result.state){
    lastMarketState='connected';
    emit('backend',{event:'ready',value:result.state});
    if(announce && !result.restored)emit('backend',{event:'auth_success',value:'WFM подключён: '+(result.state.username||'аккаунт подтверждён')});
    if(loginWindow&&!loginWindow.isDestroyed())loginWindow.close();
  }else if(result.kind==='error' && announce && lastMarketState!=='network'){
    lastMarketState='network';
    emit('notice','Не удалось проверить WFM через API. Проверь доступность api.warframe.market и попробуй позже.');
  }else if((result.kind==='waiting'||result.kind==='missing') && announce && lastMarketState!=='waiting'){
    lastMarketState='waiting';
    emit('notice','Ожидаю вход на сайте WFM. Пока API отвечает как для гостя (HTTP 401); это не ошибка программы.');
  }
  // Waiting is NORMAL for WFM's unsigned/anonymous JWT and should not generate
  // an alarming HTTP 401 message. A new cookie change automatically retries.
  return result;
}
function scheduleMarketCheck({force=false}={}){
  if(loginTimer)clearTimeout(loginTimer);
  loginTimer=setTimeout(()=>{loginTimer=null;void checkMarketSession({force,announce:true});},700);
}
async function marketLogin(useElectron=false){
  if(nativeLoginPromise)return {opened:true,native:true};
  if(legacyProbePromise)await legacyProbePromise;
  if(nativeConnected)return {opened:false,connected:true};
  if(loginWindow&&!loginWindow.isDestroyed()){
    loginWindow.focus();scheduleMarketCheck({force:true});return {opened:true};
  }
  lastMarketState=null;
  if(!engine.proc || !engine.proc.stdin.writable){
    throw new Error('Python-мост недоступен: WFM-вход невозможен.');
  }
  // If a valid session survives a portable application update, opening a
  // browser is unnecessary. Only authenticated /v2/me can confirm it.
  const cached=await checkMarketSession({force:true,announce:true});
  if(cached.kind==='connected')return {opened:false,connected:true};
  // Prefer the original 0.5.x WinForms/WebView2 profile, not a new Electron one.
  // This also supports an existing old login session without Chrome extensions.
  if(!useElectron){
    const native=await loginViaLegacyWebView2();
    if(native.opened)return native;
    // Fallback is retained for machines where WebView2 Runtime isn't installed.
    emit('notice','WebView2 недоступен. Использую резервное окно входа Electron.');
  }
  loginWindow=new BrowserWindow({width:1020,height:820,title:'WFM ВХОД — авторизация',autoHideMenuBar:false,parent:mainWindow,
    webPreferences:{partition:WFM_PARTITION,contextIsolation:true,nodeIntegration:false,sandbox:true}});
  const wc=loginWindow.webContents;
  let initialNavigation=true;
  // Explicit recovery controls: no need to close the application or recompile
  // when Chromium rejects WFM's deep link. These actions use the SAME profile.
  loginWindow.setMenu(Menu.buildFromTemplate([
    {label:'Warframe Market',submenu:[
      {label:'Главная WFM',click:()=>void wc.loadURL('https://warframe.market/').catch(()=>emit('notice','Главная страница WFM недоступна'))},
      {label:'Страница входа',click:()=>void loadMarketLoginPage(wc).then(r=>{
        if(r.kind==='home-fallback')emit('notice','Страница входа недоступна; открыта главная WFM. Нажми Sign in в меню сайта.');
        if(!r.loaded && r.kind!=='closed')emit('notice','WFM не загрузился. Проверь сеть и фильтрацию встроенного браузера.');
      })},
      {label:'Проверить подключение',click:()=>void checkMarketSession({force:true,announce:true})}
    ]}
  ]));
  wc.setWindowOpenHandler(({url})=>{
    if(isTrustedLoginUrl(url))wc.loadURL(url).catch(()=>{});
    else emit('notice','Вход WFM: переход на неизвестный домен заблокирован');
    return {action:'deny'};
  });
  wc.on('will-navigate',(event,url)=>{
    if(!isTrustedLoginUrl(url)){
      event.preventDefault();
      emit('notice','Вход WFM: заблокирован переход на сторонний сайт');
    }
  });
  wc.on('did-fail-load',(_event,code,_description,_url,isMainFrame)=>{
    // Ignore the expected first deep-link failure: loadMarketLoginPage
    // tries the public WFM page before reporting a user-visible error.
    if(isMainFrame && code!==-3 && !initialNavigation){
      emit('notice','Встроенный браузер WFM не загрузил страницу (код '+code+'). Проверь сеть или попробуй переход с главной страницы.');
    }
  });
  const onNavigation=()=>scheduleMarketCheck();
  wc.on('did-navigate',onNavigation);
  wc.on('did-navigate-in-page',onNavigation);
  loginWindow.on('closed',()=>{
    if(loginTimer){clearTimeout(loginTimer);loginTimer=null;}
    wc.removeListener('did-navigate',onNavigation);
    wc.removeListener('did-navigate-in-page',onNavigation);
    loginWindow=null;
  });
  const loaded=await loadMarketLoginPage(wc);
  initialNavigation=false;
  if(loaded.kind==='closed'){
    // A verified session may close the login window while the page loads.
    if(authSession?.lastState?.connected)return {opened:false,connected:true};
    return {opened:false};
  }
  if(loaded.kind==='home-fallback'){
    emit('notice','Прямая страница входа WFM недоступна во встроенном браузере. Открыта главная: нажми меню сайта → Sign in. Окно останется открытым.');
  }
  if(!loaded.loaded){
    emit('notice','WFM не открылся во встроенном браузере (ошибка сети '+(loaded.code??'неизвестна')+'). Проверь доступность warframe.market, VPN/прокси и защиту сети.');
    // Keep the window for retry instead of pretending WFM is unavailable to
    // everyone or closing it immediately after a failed deep link.
    loginWindow.setTitle('WFM ВХОД — соединение не установлено');
    return {opened:true,networkError:true};
  }
  scheduleMarketCheck();
  return {opened:true,fallback:loaded.kind==='home-fallback'};

}
async function logoutMarket(){
  desk.initialInquiry=null;desk.close();hideTradeOverlay();  // Prevent an earlier WebView2 verification from re-connecting after logout.
  nativeGeneration++;
  if(nativeController)nativeController.abort();
  nativeConnected=false;
  setLegacyBlocked(true); // persists even if clearing old cookies fails.
  if(loginWindow&&!loginWindow.isDestroyed())loginWindow.close();
  if(loginTimer){clearTimeout(loginTimer);loginTimer=null;}
  if(authSession)await authSession.invalidate();
  // Disconnect the Python client before clearing the saved browser session.
  const state=await engine.request('logout',{},12000);
  // WFM cookies and Steam cookies in this partition are local to TENNO TRADE.
  // Clear them on explicit Logout; normal app closure preserves them.
  await session.fromPartition(WFM_PARTITION).clearStorageData({storages:['cookies']});
  if(availableNativeHost(legacyHost())){
    const cleared=await runNativeHost({file:legacyHost(),mode:'clear',timeoutMs:12000});
    if(cleared.kind!=='cleared')emit('notice','Не удалось очистить прежнюю сессию WebView2. Автовосстановление заблокировано до нового входа.');
  }
  emit('backend',{event:'ready',value:state});
  return state;
}

app.commandLine.appendSwitch('autoplay-policy','no-user-gesture-required');
app.whenReady().then(()=>{
  const imageRoot=path.join(app.getPath('userData'),'cache','item-images');
  const databaseImageRoot=path.join(app.getPath('userData'),'cache','database-images');
  // Enforce limits for old caches too, without delaying the UI startup.
  void Promise.all([
    pruneImageCache(imageRoot,MAX_MAIN_CACHE_BYTES),
    pruneImageCache(databaseImageRoot,MAX_DATABASE_CACHE_BYTES)
  ]).catch(error=>console.warn('Image cache cleanup failed:',error.message));
  const imageRequest=makeImageRequestGate();
  session.defaultSession.protocol.handle('tenno-image',async request=>{
    try{
      const parsed=new URL(request.url);
      if(parsed.hostname!=='asset' || parsed.pathname!=='/item')return new Response('Not found',{status:404});
      const database=parsed.searchParams.get('scope')==='database';
      const root=database?databaseImageRoot:imageRoot;
      const maxBytes=database?MAX_DATABASE_CACHE_BYTES:MAX_MAIN_CACHE_BYTES;
      const key=parsed.searchParams.get('key');
      const transient=parsed.searchParams.get('transient')==='1';
      const fetcher=(url,options)=>net.fetch(url,options);
      return await imageRequest(async()=>{
        const signal=request.signal;
        const image=transient?await transientImage(key,{fetcher,signal}):await cachedImage(root,key,{fetcher,maxBytes,signal});
        signal?.throwIfAborted();
        // Chromium must not keep an extra unbounded disk cache for these images.
        return image?new Response(image.bytes,{headers:{'Content-Type':image.type,'Cache-Control':'no-store'}}):new Response('Not found',{status:404});
      },request.signal);
    }catch{return new Response('Image unavailable',{status:503});}
  });
  initMarketAuth();
  registerDesk(ipcMain,desk,engine,clipboard);
  tradeAudio=createTradeAudio(app.getPath('userData'),{
    choose:()=>chooseTradeWave(desk,dialog),preview:(settings,pending)=>playTradeSound(settings,true,pending)
  });
  ipcMain.handle('desk-audio',(event,request)=>{
    if(!desk.owns(event.sender))throw new Error('Нет доступа');
    return tradeAudio.handle(request);
  });
  ipcMain.handle('arsenyx-public',async(event,slug)=>{
    if(event.sender!==mainWindow?.webContents)throw Error('Нет доступа');
    return require('./arsenyx.cjs').publicBuild(slug);
  });
  ipcMain.handle('health',()=>logHealth);
  ipcMain.handle('test-notification',()=>{alertTrade({sender:'ТЕСТ',item:'Проверка',price:0},true);return true;});
  // Optional stock context can arrive after prices or the next opening.
  ipcMain.on('relic-advice',(event,id,rows)=>{
    const state=relicOverlayState;
    if(event.sender!==mainWindow?.webContents || !rewardSession.matches(id) ||
       !state || state.pending || !Array.isArray(rows) || rows.length>4 ||
       !relicOverlay || relicOverlay.isDestroyed())return;
    const count=n=>Number.isSafeInteger(n)&&n>=0?n:null;
    for(const item of state.matches){
      if(!item?.slug || item.problem)continue;
      const row=rows.find(r=>r?.slug===item.slug);
      if(!row)continue;
      item.advice={owned:count(row.owned),have:count(row.have),total:count(row.total),
        reason:['Нужна','Висп','Мастерство','Цель'].includes(row.reason)?row.reason:''};
    }
    if(!relicOverlay.webContents.isLoading())
      relicOverlay.webContents.send('relic-advice',{opening_id:id,matches:state.matches});
  });
  // Only accept a paint acknowledgement for the current renderer and a
  // completed scan. No item labels, player names or screenshots enter the log.
  ipcMain.on('relic-painted',(event,id)=>{
    const state=relicOverlayState;
    if(event.sender!==relicOverlay?.webContents || !rewardSession.matches(id) ||
        !state || state.pending || state.painted || !Number.isFinite(state.detected_at_ms))return;
    state.painted=true;
    const delivery=Date.now()-state.detected_at_ms;
    if(delivery<0 || delivery>30000)return;
    diag.append('relic_painted',{code:id,stage:state.phase,result:'visible',
      elapsed_ms:state.detection_ms+delivery},path.join(diag.folder(),'relic-renderer.log'));
  });
  ipcMain.handle('guide-catalog',async(event,localOnly,revision)=>{
    if(!guide.owns(event.sender))return {ok:false,error:'Нет доступа'};
    try{return {ok:true,data:await readGuide(localOnly,revision)};}
    catch{return {ok:false,error:'Не удалось прочитать справочник. Проверь подключение к движку.'};}
  });
  ipcMain.handle('guide-relic',async(event,name)=>{
    if(!guide.owns(event.sender))return {ok:false,error:'Нет доступа'};
    try{return {ok:true,data:await readGuideRelic(engine,name)};}
    catch{return {ok:false,error:'Таблица наград недоступна'};}
  });
  ipcMain.handle('guide-close',event=>{if(guide.owns(event.sender))guide.close();});
  ipcMain.handle('world-overlay-show',event=>event.sender===mainWindow?.webContents?
    triggerWorldOverlay({preview:true}):{ok:false,error:'Нет доступа'});
  ipcMain.handle('game-info-show',(event,data)=>event.sender===mainWindow?.webContents?
    showGameInfoOverlay(data):{ok:false,error:'Оверлей недоступен'});
  ipcMain.handle('game-info-close',event=>{
    if(event.sender!==mainWindow?.webContents)return false;
    hideGameInfoOverlay();return true;
  });
  ipcMain.handle('api-call',async(_event,command,args)=>{
    if(_event.sender!==mainWindow?.webContents)return {ok:false,error:'Нет доступа'};
    const started=Date.now();
    const result=await forwardApiCall(engine,command,args);
    if(command==='world' && result.ok){
      lastWorldState=result.data;lastWorldReceived=Date.now();
    }
    if(command==='world')diag.append('world_ipc',{
      result:result.ok?'ok':'failed',
      elapsed_ms:Date.now()-started,
      error_type:result.ok?'none':'backend_rejected',
    });
    return result;
  });
  // No caller-provided paths: the renderer can only operate on our diagnostics.
  ipcMain.handle('diagnostics-copy',()=>{
    try{
      const text=diag.allText();
      clipboard.writeText(text);
      return {ok:true,lines:text.split('\n').length-1};
    }catch{return {ok:false,error:'Не удалось прочитать журнал'};}
  });
  ipcMain.handle('diagnostics-save',async()=>{
    try{
      const text=diag.allText();
      const choice=await dialog.showSaveDialog(mainWindow,{
        title:'Сохранить диагностический журнал',defaultPath:'TENNO_TRADE_worldstate.txt',
        filters:[{name:'Текстовый файл',extensions:['txt']}],
      });
      if(choice.canceled||!choice.filePath)return {ok:false,cancelled:true};
      await fs.promises.writeFile(choice.filePath,text,'utf8');
      return {ok:true};
    }catch{return {ok:false,error:'Не удалось сохранить журнал'};}
  });
  ipcMain.handle('diagnostics-open',()=>{
    try{
      const file=diag.location();
      fs.mkdirSync(path.dirname(file),{recursive:true});
      if(!fs.existsSync(file))diag.append('log_opened',{result:'created'});
      shell.showItemInFolder(file);
      return {ok:true};
    }catch{return {ok:false,error:'Не удалось открыть папку с журналом'};}
  });

  ipcMain.handle('riven-image',async(event,pair)=>{
    if(event.sender!==mainWindow?.webContents||typeof pair!=='boolean')return {ok:false,error:'Нет доступа'};
    try{
      const choice=await dialog.showOpenDialog(mainWindow,{title:'Выбрать снимок карточки Разлома (PNG до 8 МБ)',
        properties:['openFile'],filters:[{name:'PNG',extensions:['png']}]});
      if(choice.canceled||!choice.filePaths.length)return {cancelled:true};
      if(event.sender!==mainWindow?.webContents)return {ok:false,error:'Нет доступа'};
      return {ok:true,data:await engine.request('riven_ocr_file',{path:choice.filePaths[0],pair},20000)};
    }catch(error){return {ok:false,error:String(error.message||error).slice(0,200)};}
  });
  ipcMain.handle('game-source',async(event,enabled)=>{
    if(event.sender!==mainWindow?.webContents||typeof enabled!=='boolean')return {ok:false};
    const args={};
    if(enabled){
      const choice=await dialog.showOpenDialog(mainWindow,{title:'Следить за изменениями снимка до выхода из Tenno Trade',
        properties:['openFile'],filters:[{name:'Инвентарь',extensions:['json']}]});
      if(choice.canceled||!choice.filePaths.length)return {cancelled:true};
      args.path=choice.filePaths[0];
    }
    try{return {ok:true,data:await engine.request('game_source',args)};}
    catch{return {ok:false,error:'Не удалось подключить источник инвентаря'};}
  });
  ipcMain.handle('choose-inventory',async()=>{
    const result=await dialog.showOpenDialog(mainWindow,{title:'Импорт инвентаря',properties:['openFile'],filters:[{name:'JSON инвентарь',extensions:['json']}]});
    if(result.canceled||!result.filePaths.length)return {cancelled:true};
    try{return {ok:true,data:await engine.request('import_inventory',{path:result.filePaths[0]},100000)};}
    catch(e){return {ok:false,error:e.message};}
  });
  ipcMain.handle('login-market',()=>marketLogin());
  ipcMain.handle('logout-market',logoutMarket);
  engine.on('event',event=>{
    if(event.event==='game_tip_closed'){
      if(gameInfoPendingAuto||gameInfoOverlay?.gameTip)hideGameInfoOverlay();
      return;
    }
    if(event.event==='game_advice'){
      void showGameInfoOverlay(event.value,{automatic:true});
      return;
    }
    // Automatic Riven capture is unavailable until a positive visual guard exists.
    if(event.event==='riven_comparison')return;
    if(event.event==='log_health'){
      const h=event.value;
      logHealth={...h,file:h.path,wfm:h.market,incoming:h.detected};
      emit('health',logHealth);
      return;
    }
    if(event.event==='wfm_whisper'){
      if(!alertTrade({...event.value,timestamp:new Date(event.value.stamp*1000).toISOString()}))return;
    }
    if(['wfm_whisper','game_trade','orders_changed','inventory_changed'].includes(event.event)
       && desk.win && !desk.win.isDestroyed())desk.win.webContents.send('desk-change',event.event,event.event==='wfm_whisper'?event.value.id:null);
    if(event.event==='wfm_whisper')return;
    // Invalidate only. The backend payload can contain private inventory data.
    if(['public_cache','relic_tables_changed','relic_catalog_ready'].includes(event.event)
       && guide.win && !guide.win.isDestroyed())guide.win.webContents.send('guide-refresh');
    emit('backend',event);
    if(event.event==='relic' && Array.isArray(event.value?.matches)){
      void desk.dismiss();
      showRelicOverlay(event.value);
    }
    if(event.event==='relic_closed' && rewardSession.matches(event.value?.opening_id)){
      hideRelicOverlay();
    }
    if(event.event==='relic_prices' && rewardSession.matches(event.value?.opening_id) && relicOverlay && !relicOverlay.isDestroyed()){
      const update=event.value;
      if(typeof update?.slug==='string' && relicOverlayState){
        for(const item of relicOverlayState.matches){
          if(item.slug===update.slug)item.market=update.market;
        }
        // Events may arrive before the transparent window finishes loading.
        if(!relicOverlay.webContents.isLoading()){
          relicOverlay.webContents.send('relic-price',update);
        }
      }
    }
    if(event.event==='ready'){
      void (async()=>{
        const electron=await checkMarketSession({announce:false});
        if(electron.kind!=='connected' && legacyAllowed())await restoreLegacySession();
      })();
    }
  });
  engine.on('status',info=>{
    desk.close();
    hideRelicOverlay();
    if(gameInfoPendingAuto||gameInfoOverlay?.gameTip)hideGameInfoOverlay();
    diag.append('backend_status',{result:'unavailable'});
    emit('notice',info);
  });
  diag.append('app_start',{
    version:app.getVersion(),frozen:app.isPackaged,
    engine_found:!app.isPackaged||fs.existsSync(path.join(process.resourcesPath,'tenno_engine','tenno_engine.exe')),
  });
  engine.start();openWindow();
  registerOverlayKeys();
});
app.on('before-quit',()=>{
  nativeGeneration++;nativeController?.abort();
  if(process.platform==='win32'){
    for(const slot of Object.values(shortcuts))if(slot.active)globalShortcut.unregister(slot.key);
  }
  guide.close();
  hideWorldOverlay();
  desk.close();engine.stop();
  hideTradeOverlay();
  hideRelicOverlay();
});
app.on('window-all-closed',()=>app.quit());
