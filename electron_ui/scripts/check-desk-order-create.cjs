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
const calls=[];let win,connected=true,available=3,quoteError='',nextResult='ok',nextTtl=10,refreshFail=false,draft,orders=[],counter=0;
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
      return {item:items.find(o=>o.item_id===args.item_id),checked:Date.now()/1000,ttl:120,stale:false,
        available:args.include_stock?available:null,stock_reason:available===null?'Нужна синхронизация инвентаря.':'',
        buyers:offers('buy',args.rank),sellers:offers('sell',args.rank)};
    case 'desk_preview':
      draft={...args};return {ticket:'fixture-'+(++counter),expires_in:nextTtl,
        summary:(args.type==='sell'?'Продажа':'Покупка')+' · Поток Прайм\nРанг '+args.rank+'\n'+args.quantity+' шт. · '+args.platinum+' пл. за 1 шт. · всего '+args.quantity*args.platinum+' пл. · виден'};
    case 'market_confirm':
      assert.equal(args.confirmed,true);await wait(100);
      if(nextResult==='unknown')return {uncertain:true,mutation_confirmed:false,message:'Не удалось получить подтверждение WFM.'};
      orders=[{id:'confirmed',itemId:draft.item_id,type:draft.type,platinum:draft.platinum,quantity:draft.quantity,rank:draft.rank,visible:true,name_ru:items[0].name}];
      return {uncertain:false,mutation_confirmed:true,order_id:'confirmed',message:'WFM подтвердил изменение.'};
    case 'orders':if(refreshFail)throw Error('429');return true;
    default:throw Error('Unexpected fixture command '+command);
  }
}};
const count=c=>calls.filter(v=>v.command===c).length;
app.whenReady().then(async()=>{
  session.defaultSession.webRequest.onBeforeRequest({urls:['http://*/*','https://*/*']},(_,done)=>done({cancel:true}));
  win=new BrowserWindow({width:728,height:426,useContentSize:true,frame:false,show:false,paintWhenInitiallyHidden:true,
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
  async function review(){await click('.order-primary');await until("!!document.querySelector('.receipt-summary')");}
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
  await review();assert.equal(count('market_confirm'),0);
  assert.deepEqual(draft,{action:'create',type:'sell',item_id:'p',platinum:68,quantity:2,visible:true,rank:10});
  win.webContents.send('desk-change','wfm_whisper');await wait(70);
  assert.match(await text(),/Новые обращения: 1/);assert.match(await text(),/Всё верно/);
  await checkGeometry();await screenshot('03-desk-review-728x426');
  await js("window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))");
  await until("!!document.querySelector('.order-editor')");assert.equal(count('market_confirm'),0);
  nextTtl=.12;await review();await until("document.body.innerText.includes('Время проверки истекло')");assert.equal(count('market_confirm'),0);
  nextTtl=10;await review();win.webContents.send('desk-change','inventory_changed');
  await until("document.body.innerText.toLowerCase().includes('данные изменились')");assert.equal(count('market_confirm'),0);
  quoteError='429 Too Many Requests';await click('.order-marketline button');await until("document.body.innerText.includes('Подожди')");assert.ok(await js(el('.order-primary')+'.disabled'));
  quoteError='';available=null;await click('.order-marketline button');await until("document.body.innerText.includes('Нужна синхронизация')");assert.ok(await js(el('.order-primary')+'.disabled'));
  available=3;await click('.order-marketline button');await review();
  await js("{const e=document.querySelector('.order-primary');e.click();e.click();}");
  await until("document.body.innerText.includes('Ордер опубликован')");assert.equal(count('market_confirm'),1);
  await screenshot('04-desk-success-728x426');await click('.order-primary');
  await until("!!document.querySelector('.deal .primary')");assert.ok(calls.some(c=>c.command==='desk_view'&&c.args.order_id==='confirmed'&&c.args.manual===true));
  available=null;await newDraft();await terms('buy');assert.equal(await js(el('.order-primary')+'.disabled'),false);
  nextResult='unknown';await review();await click('.order-primary');await until("document.body.innerText.includes('Публикация не подтверждена')");
  assert.equal(count('market_confirm'),2);refreshFail=true;await click('.order-primary');await until("document.body.innerText.includes('Подожди')");assert.equal(count('market_confirm'),2);
  await win.reload();await until("document.body.innerText.includes('Сверь свои ордера')");assert.ok(await js(el('.desk-new')+'.disabled'));
  refreshFail=false;await click('footer button');await until("!document.querySelector('.desk-new').disabled");assert.equal(count('market_confirm'),2);
  connected=false;await win.reload();await newDraft();await terms('buy');assert.ok(await js(el('.order-primary')+'.disabled'));assert.match(await text(),/Войди в WFM/);
  console.log('PASS production Windows desk: search race + keyboard, BUYS without stock, exact SELL rank/capacity, deliberate price, totals, layouts 728×426 and 560×345, two-stage preview, expiry, whisper, invalidation, 429/unknown stock, one confirm, confirmed order selection, no uncertain retry + reopen/reconcile, disconnect. Offline fixture only.');
  fs.writeFileSync(path.join(output,'result.json'),JSON.stringify({pass:true,checks:count('desk_preview'),confirmRequests:count('market_confirm'),network:'blocked',screenshots:5}));
  app.exit(0);
}).catch(e=>{fs.writeFileSync(path.join(output,'result.json'),JSON.stringify({pass:false,error:e.stack}));console.error(e);app.exit(1);});
