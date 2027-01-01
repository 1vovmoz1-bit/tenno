'use strict';
// A sandboxed production renderer + its real preload/IPC handlers. Only the engine is a fixture.
// Run after npm run build: electron scripts/check-desk-order-create.cjs [evidence dir] [native dir].
const {app,BrowserWindow,ipcMain,session}=require('electron');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const output=path.resolve(process.argv[2]||'build_logs/desk-create');
const native=path.resolve(process.argv[3]||path.join(__dirname,'../native'));
const {registerDesk}=require(path.join(native,'trade-desk.cjs'));
fs.mkdirSync(output,{recursive:true});
app.setPath('userData',fs.mkdtempSync(path.join(output,'test-profile-')));
const items=[{item_id:'p',name:'Поток Прайм',name_en:'Primed Flow',max_rank:10},{item_id:'f',name:'Поток',name_en:'Flow',max_rank:5}].map(o=>({...o,stale:false,tradable:true}));
const calls=[];let win,connected=true,available=3,quoteError='',nextResult='ok',nextTtl=10,bookTtl=120,previewError='',previewGate=null,confirmGate=null,refreshFail=false,draft,orders=[],counter=0;
const offers=(type,rank)=>[{rank,status:'ingame',quantity:6,per_trade:1,platinum:type==='buy'?52:68}];
const engine={async request(command,args={}){
  calls.push({command,args});
  switch(command){
    case 'desk_view':return {rows:[],id:null,orders,candidates:[],connected,selected:orders.some(o=>o.id===args.order_id)?args.order_id:'',stock:{}};
    case 'market_search':{
      const english=args.query==='flow',old=args.query==='old';
      if(old)await wait(460);
      return {items:old?[{...items[1],name:'Устаревший ответ'}]:english||args.query.includes('по')?items:[],total:old?1:2,offset:0,stale:false};
    }
    case 'market_book':
      if(quoteError)throw Error(quoteError);
      return {item:items.find(o=>o.item_id===args.item_id),checked:Date.now()/1000,ttl:bookTtl,stale:false,
        available:args.include_stock?available:null,stock_reason:available===null?'Нужна синхронизация инвентаря.':'',
        buyers:offers('buy',args.rank),sellers:offers('sell',args.rank)};
    case 'desk_preview':
      draft={...args};if(previewGate)await previewGate;if(previewError)throw Error(previewError);return {ticket:'fixture-'+(++counter),expires_in:nextTtl,
        summary:(args.type==='sell'?'Продажа':'Покупка')+' · Поток Прайм\nРанг '+args.rank+'\n'+args.quantity+' шт. · '+args.platinum+' пл. за 1 шт. · всего '+args.quantity*args.platinum+' пл. · виден'};
    case 'market_confirm':
      assert.equal(args.confirmed,true);if(confirmGate)await confirmGate;else await wait(100);
      if(nextResult==='rejected')throw Error('WFM отклонил публикацию.');
      if(nextResult==='unknown')return {uncertain:true,mutation_confirmed:false,message:'Не удалось получить подтверждение WFM.'};
      orders=[{id:'confirmed',itemId:draft.item_id,type:draft.type,platinum:draft.platinum,quantity:draft.quantity,rank:draft.rank,visible:nextResult!=='hidden',name_ru:items[0].name}];
      return {uncertain:false,mutation_confirmed:true,order_id:'confirmed',message:'WFM подтвердил изменение.'};
    case 'orders':if(refreshFail)throw Error('429');return true;
    default:throw Error('Unexpected fixture command '+command);
  }
}};
const count=c=>calls.filter(v=>v.command===c).length;
app.whenReady().then(async()=>{
  session.defaultSession.webRequest.onBeforeRequest({urls:['http://*/*','https://*/*']},(_,done)=>done({cancel:true}));
  win=new BrowserWindow({width:728,height:426,useContentSize:true,frame:false,backgroundColor:'#0e1b23',show:false,paintWhenInitiallyHidden:true,
    webPreferences:{preload:path.join(native,'desk-preload.cjs'),contextIsolation:true,sandbox:true,nodeIntegration:false,backgroundThrottling:false,offscreen:true}});
  const desk={win,owns:s=>s===win.webContents,dismiss:()=>{throw Error('Unexpected window dismissal');}};
  registerDesk(ipcMain,desk,engine,{writeText(){throw Error('Unexpected clipboard use');}});
  const js=code=>win.webContents.executeJavaScript(code);
  const el=sel=>'document.querySelector('+JSON.stringify(sel)+')';
  const until=async(expr)=>{for(let i=0;i<100;i++){if(await js(expr))return;await wait(35);}throw Error('Timeout: '+expr+' / '+(await js('document.body.innerText')));};
  const click=async(sel)=>{await until(el(sel)+' && !'+el(sel)+'.disabled');await js(el(sel)+'.click()');};
  const input=(sel,value,type='input')=>js('{const e='+el(sel)+';e.value='+JSON.stringify(String(value))+';e.dispatchEvent(new Event('+JSON.stringify(type)+',{bubbles:true}));}');
  const text=()=>js('document.body.innerText');
  const screenshot=async(name)=>{win.webContents.invalidate();await js('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))');await wait(220);const shot=await win.webContents.capturePage();assert.ok(!shot.isEmpty());fs.writeFileSync(path.join(output,name+'.png'),shot.toPNG());};
  const checkGeometry=async()=>{
    const geom=await js(`(()=>{const e=document.querySelector('.order-primary'),b=e.getBoundingClientRect();return {w:innerWidth,h:innerHeight,x:b.left,y:b.top,r:b.right,b:b.bottom,overflow:[...document.querySelectorAll('main,.order-create,.order-catalog,.order-editor,.order-command')].filter(s=>s.scrollWidth>s.clientWidth+1).map(s=>s.className)}})()`);
    assert.deepEqual(geom.overflow,[]);assert.ok(geom.x>=0&&geom.r<=geom.w+1&&geom.y>=0&&geom.b<=geom.h+1,JSON.stringify(geom));
  };
  async function newDraft(q='flow'){
    await click('.desk-new');await until("document.activeElement?.type==='search'");
    await input('.order-search input',q);
    await until("document.querySelectorAll('.order-hit').length===2");await click('.order-hit');
    await until("document.querySelector('.order-variants select') && document.querySelector('.order-fresh')");
  }
  async function terms(side='sell'){
    if(side==='sell')await click('.order-types button:nth-child(2)');
    await until("document.querySelector('.order-variants select') && document.querySelector('.order-fresh')");
    await input('.order-variants select',10,'change');await until("!!document.querySelector('.order-cue')");
    assert.equal(await js(el('.order-terms label:nth-child(2) input')+'.value'),'');
    await input('.order-terms label:first-child input',2);await click('.order-cue');
  }
  const pending="localStorage.getItem('tenno.desk.create.pending.v1')";
  const unlockForm=()=>until("document.querySelector('.order-workspace') && !document.querySelector('.order-workspace').inert");
  async function holdPreview(){
    let release;previewGate=new Promise(r=>release=r);
    const before=count('desk_preview');
    await click('.order-primary');for(let i=0;i<100&&count('desk_preview')===before;i++)await wait(20);
    assert.equal(count('desk_preview'),before+1);
    assert.ok(await js("document.querySelector('.order-workspace').inert && [...document.querySelectorAll('.order-workspace button,.order-workspace input,.order-workspace select')].every(e=>e.disabled)"));
    assert.equal(await js(pending),null);
    return ()=>{previewGate=null;release();};
  }
  await win.loadFile(path.join(__dirname,'../dist/trade-desk.html'));
  await until("document.querySelector('.desk-new') && !document.querySelector('.desk-new').disabled");
  await screenshot('00-desk-entry');
  await click('.desk-new');await input('.order-search input','old');
  await wait(245);await input('.order-search input','поток');await until("document.querySelectorAll('.order-hit').length===2");await wait(265);
  assert.doesNotMatch(await text(),/Устаревший ответ/);
  await js("document.querySelector('.order-search input').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}))");
  assert.equal(await js("document.activeElement.className"),'order-hit');
  await click('.order-hit');await until("!!document.querySelector('.order-fresh')");
  assert.equal(calls.find(c=>c.command==='market_book').args.include_stock,false);
  await terms();assert.equal(await js(el('.order-primary')+'.disabled'),false);
  assert.match(await text(),/Итого: 136 пл/);
  await input('.order-terms label:first-child input',4);assert.equal(await js(el('.order-primary')+'.disabled'),true);
  await input('.order-terms label:first-child input',2);
  await checkGeometry();await screenshot('01-desk-form-728x426');
  win.setContentSize(560,345);await wait(110);await checkGeometry();
  await js(el('.order-cue')+".scrollIntoView({block:'nearest'})");await screenshot('02-desk-form-560x345');
  win.setContentSize(728,426);await wait(110);
  assert.match(await text(),/Ордер будет виден другим игрокам на WFM/);
  assert.equal(await js(el('.order-primary')+'.innerText'),'Опубликовать на WFM');
  assert.equal(count('desk_preview'),0);assert.equal(count('market_confirm'),0);
  let release=await holdPreview();
  assert.deepEqual(draft,{action:'create',type:'sell',item_id:'p',platinum:68,quantity:2,visible:true,rank:10});
  win.webContents.send('desk-change','wfm_whisper');await wait(70);
  assert.match(await text(),/Новые обращения: 1/);assert.doesNotMatch(await text(),/Всё верно/);
  await js("window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))");
  await until("document.body.innerText.includes('Публикация отменена')");
  release();await unlockForm();assert.equal(count('market_confirm'),0);assert.equal(await js(pending),null);

  release=await holdPreview();await js("window.dispatchEvent(new Event('blur'))");
  release();await unlockForm();assert.match(await text(),/потерял фокус/);assert.equal(count('market_confirm'),0);assert.equal(await js(pending),null);
  await js("window.dispatchEvent(new Event('focus'))");

  nextTtl=.12;release=await holdPreview();await wait(155);release();await unlockForm();
  assert.match(await text(),/Время проверки истекло/);assert.equal(count('market_confirm'),0);assert.equal(await js(pending),null);
  nextTtl=0;await click('.order-primary');await until("document.body.innerText.includes('действительное подтверждение')");
  assert.equal(count('market_confirm'),0);assert.equal(await js(pending),null);nextTtl=10;
  previewError='429 Too Many Requests';await click('.order-primary');await until("document.body.innerText.includes('Подожди')");
  assert.equal(count('market_confirm'),0);assert.equal(await js(pending),null);previewError='';

  release=await holdPreview();win.webContents.send('desk-change','inventory_changed');
  await until("document.body.innerText.toLowerCase().includes('данные изменились')");release();await unlockForm();
  assert.equal(count('market_confirm'),0);assert.equal(await js(pending),null);
  quoteError='429 Too Many Requests';await click('.order-marketline button');await until("document.body.innerText.includes('Подожди')");assert.ok(await js(el('.order-primary')+'.disabled'));
  quoteError='';available=null;await click('.order-marketline button');await until("document.body.innerText.includes('Нужна синхронизация')");assert.ok(await js(el('.order-primary')+'.disabled'));

  available=3;await click('.order-marketline button');await until("!document.querySelector('.order-primary').disabled");
  release=await holdPreview();await win.reload();await until("document.querySelector('.desk-new') && !document.querySelector('.desk-new').disabled");
  release();await wait(100);assert.equal(count('market_confirm'),0);assert.equal(await js(pending),null);
  await newDraft();await terms();bookTtl=.6;
  await click('.order-marketline button');await until("!document.querySelector('.order-primary').disabled");
  release=await holdPreview();await wait(625);release();await unlockForm();
  assert.equal(count('market_confirm'),0);assert.equal(await js(pending),null);
  bookTtl=120;await click('.order-marketline button');await until("!document.querySelector('.order-primary').disabled");

  const before=count('desk_preview');release=await holdPreview();
  // Repeated clicks (and attempts to edit) while both phases are locked never start another publication.
  await js("{const e=document.querySelector('.order-primary');e.click();e.click();}");
  win.webContents.send('desk-change','wfm_whisper');await wait(45);
  let finishConfirm;confirmGate=new Promise(r=>finishConfirm=r);release();
  await until("document.body.innerText.includes('Публикуем ордер. Ждём WFM')");
  assert.ok(await js("document.querySelector('.order-workspace').inert && [...document.querySelectorAll('.order-workspace button,.order-workspace input,.order-workspace select')].every(e=>e.disabled)"));
  assert.equal(await js(pending),'1');assert.equal(count('market_confirm'),1);
  await js("{const e=document.querySelector('.order-primary');e.click();e.click();window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));}");
  assert.equal(count('desk_preview'),before+1);assert.equal(count('market_confirm'),1);confirmGate=null;finishConfirm();
  await until("document.querySelector('.desk-toast')?.textContent.includes('Готово') && !!document.querySelector('.deal .primary')");assert.equal(await js(pending),null);
  const toast=await js("(()=>{const e=document.querySelector('.desk-toast'),s=getComputedStyle(e),b=e.getBoundingClientRect();return [e.closest('[aria-live]')?.getAttribute('aria-live'),s.pointerEvents,s.borderTopWidth,s.boxShadow,b.width,b.height,b.bottom<=innerHeight];})()");
  assert.deepEqual(toast.slice(0,4),['polite','none','0px','none']);assert.ok(toast[4]<110&&toast[5]<=28&&toast[6],JSON.stringify(toast));
  assert.equal(await js("document.querySelector('.sheet h2[tabindex]')?.textContent"),items[0].name);
  assert.equal(await js("document.activeElement?.textContent"),items[0].name);
  assert.doesNotMatch(await text(),/Ордер опубликован|WFM подтвердил публикацию|К моим ордерам/);
  assert.doesNotMatch(await text(),/Всё верно/);
  assert.equal(count('market_confirm'),1);await screenshot('03-desk-success-728x426');
  await until("!document.querySelector('.desk-toast')");await screenshot('04-desk-order-728x426');
  await until("!!document.querySelector('.deal .primary')");assert.ok(calls.some(c=>c.command==='desk_view'&&c.args.order_id==='confirmed'&&c.args.manual===true));
  const panelStyles=await js("['main.desk','.matches','.columns>.sheet','.deal'].map(k=>{const s=getComputedStyle(document.querySelector(k));return [parseFloat(s.borderTopLeftRadius),s.borderTopColor]})");
  assert.ok(panelStyles.every(([r,c])=>r>=8&&r<=12&&c==='rgba(0, 0, 0, 0)'),JSON.stringify(panelStyles));
  available=null;await newDraft();await terms('buy');assert.equal(await js(el('.order-primary')+'.disabled'),false);
  nextResult='unknown';await click('.order-primary');await until("document.body.innerText.includes('Публикация не подтверждена')");
  assert.equal(await js(el('.desk-toast')),null);assert.equal(count('market_confirm'),2);refreshFail=true;await click('.order-primary');await until("document.body.innerText.includes('Подожди')");assert.equal(count('market_confirm'),2);
  await win.reload();await until("document.body.innerText.includes('Сверь свои ордера')");assert.ok(await js(el('.desk-new')+'.disabled'));
  refreshFail=false;await click('footer button');await until("!document.querySelector('.desk-new').disabled");assert.equal(count('market_confirm'),2);
  await newDraft();await terms('buy');nextResult='hidden';await click('.order-primary');
  await until("document.body.innerText.includes('Не удалось открыть ордер')");assert.equal(await js(pending),'1');
  assert.equal(await js(el('.desk-toast')),null);assert.equal(count('market_confirm'),3);
  orders[0].visible=true;const getCount=count('orders');await click('.order-primary');
  await until("!!document.querySelector('.desk-toast')");assert.equal(count('orders'),getCount+1);assert.equal(count('market_confirm'),3);
  await newDraft();await terms('buy');nextResult='rejected';await click('.order-primary');
  await until("document.body.innerText.includes('WFM отклонил публикацию.')");assert.equal(await js(el('.desk-toast')),null);
  assert.equal(count('market_confirm'),4);await click('.order-primary');await until("!!document.querySelector('.desk-new')");
  assert.equal(await js(pending),null);assert.equal(count('market_confirm'),4);
  connected=false;await win.reload();await newDraft();await terms('buy');assert.ok(await js(el('.order-primary')+'.disabled'));assert.match(await text(),/Войди в WFM/);
  console.log('PASS production Windows desk: search race + keyboard, BUYS without stock, exact SELL rank/capacity, deliberate price, totals, layouts 728×426 and 560×345, one-click publication with internal preview, freeze, cancelled/blurred/reloaded preflight, ticket/quote expiry, whisper, invalidation, 429/unknown stock, no duplicate confirm, borderless timed toast + focused exact order, soft panels, verified but hidden order recovery, rejected confirmation, no uncertain retry + reopen/reconcile, disconnect. Offline fixture only.');
  fs.writeFileSync(path.join(output,'result.json'),JSON.stringify({pass:true,checks:count('desk_preview'),confirmRequests:count('market_confirm'),network:'blocked',screenshots:5}));
  app.exit(0);
}).catch(e=>{fs.writeFileSync(path.join(output,'result.json'),JSON.stringify({pass:false,error:e.stack}));console.error(e);app.exit(1);});
