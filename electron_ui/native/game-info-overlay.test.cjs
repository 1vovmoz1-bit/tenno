'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {gameInfoPayload}=require('./game-info-payload.cjs');

test('ore/fish cards preserve only source-backed guide fields',()=>{
 const source={kind:'resource',category:'Fish',name:'Мюркрей',zone:'Равнины Эйдолона',
   habitat:'Океан',phase:'Ночь',bait:'Приманка',equipment:'Копьё',rawSecrets:{token:'private'}};
 const clean=gameInfoPayload(source);
 assert.deepEqual(Object.keys(clean).sort(),['kind','category','name','zone','habitat','phase','bait','equipment','rarity'].sort());
 assert.equal(clean.zone,'Равнины Эйдолона');
 assert.ok(!('rawSecrets' in clean));
 assert.equal(gameInfoPayload({...source,category:'Warframes'}),null);
 assert.equal(gameInfoPayload({...source,name:''}),null);
});

test('deprecated order overlay is rejected',()=>{
 assert.equal(gameInfoPayload({kind:'order',name:'Джаху',type:'sell',price:8,quantity:4}),null);
});

function renderOverlay(){
 const html=fs.readFileSync(path.join(__dirname,'game-info-overlay.html'),'utf8');
 const callback={};const elements=new Map();
 function element(id){
   if(!elements.has(id))elements.set(id,{textContent:'',hidden:false,src:'',children:[],append(x){this.children.push(x);},replaceChildren(){this.children=[];}});
   return elements.get(id);
 }
 const script=html.match(/<script>([\s\S]*?)<\/script>/)?.[1];
 assert.ok(script);
 vm.runInNewContext(script,{window:{tradeOverlay:{onGameInfo(fn){callback.receive=fn;}}},document:{getElementById:element,createElement:()=>element(Symbol())}});
 return {html,callback,element};
}

test('resource preview keeps the catalog title and shows the original name only once',()=>{
 const {callback,element}=renderOverlay();
 const db=fs.readFileSync(path.join(__dirname,'..','src','ItemDatabase.svelte'),'utf8');
 const title=db.match(/const title=([^;]+);/)?.[1];
 const payload=db.match(/showGameInfo\((\{[^}]+\})\)/)?.[1];
 assert.ok(title && payload);
 for(const [selected,expected] of [
   [{category:'Fish',name:'Norg',name_ru:'Норг',search_alias:'Другой вариант'},'Норг'],
   [{category:'Ores',name:'Pyrol',search_alias:'Пирол'},'Пирол'],
   [{category:'Gems',name:'Amarast'},'Amarast']
 ]){
   const data=vm.runInNewContext(`const title=${title};(${payload})`,{selected});
   callback.receive(gameInfoPayload(data));
   assert.equal(element('name').textContent,expected);
   assert.equal(element('summary').textContent.includes(selected.name),expected!==selected.name);
 }
});

test('game overlay uses trusted textContent and icon path, never order POSTs',()=>{
 const {html,callback,element}=renderOverlay();
 callback.receive(gameInfoPayload({kind:'resource',category:'Fish',name:'<script>alert(1)</script>',zone:'Цетус',habitat:'Море',bait:'',equipment:'Копьё'}));
 assert.match(element('name').textContent,/script/);
 assert.equal(element('money').hidden,true);
 assert.doesNotMatch(html,/kind==='order'/);
 assert.doesNotMatch(html,/window\.tenno\.call\(|fetch\(/);
});

test('game preview is IPC read-only and separate from trade and relic windows',()=>{
 const main=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
 const preload=fs.readFileSync(path.join(__dirname,'preload.cjs'),'utf8');
 const db=fs.readFileSync(path.join(__dirname,'..','src','ItemDatabase.svelte'),'utf8');
 const ui=fs.readFileSync(path.join(__dirname,'..','src','App.svelte'),'utf8');
 assert.match(main,/gameInfoOverlay/);
 assert.match(main,/game-info-show/);
 assert.match(main,/setIgnoreMouseEvents\(true/);
 assert.match(preload,/showGameInfo/);
 assert.match(db,/kind:'resource'/);
 assert.doesNotMatch(ui,/showGameInfo\(\{kind:'order'/);
});

test('Riven preview only passes bounded stats, handles unknowns and zero rolls',()=>{
 const {callback,element}=renderOverlay();
 const attributes=[{name:'Урон',value:100.5,unit:'%'},{name:'Отдача',value:-11,unit:'%'}];
 const card={text:'private',weapon:'Торид',rank:9,cycles:0,attributes};
 const data=gameInfoPayload({kind:'riven',cards:[card,{...card,rank:8}]});
 assert.doesNotMatch(JSON.stringify(data),/private/);
 assert.equal(data.cards[0].rank,null);
 callback.receive(data);
 const [left,right]=element('tips').children;
 assert.equal(left.children[0].textContent,'Старый · Торид');
 assert.equal(right.children[0].textContent,'Новый · Торид');
 assert.equal(left.children[1].textContent,'Ранг — · Циклы 0');
 assert.equal(right.children[2].textContent,'+100,5% Урон');
 callback.receive(gameInfoPayload({kind:'riven',cards:[card]}));
 assert.equal(element('tips').children.length,1);
 for(const cards of [[],[card,card,card],[null],[{attributes:[...attributes,{name:'damage',value:NaN,unit:'%'}]}]])
   assert.equal(gameInfoPayload({kind:'riven',cards}),null);
});

test('selection overlay retains order, strips extras and resets for resource guide',()=>{
 const {callback,element}=renderOverlay();
 const rows=Array.from({length:4},(_,i)=>({label:'Часть '+i,value:'0 пл · 15 дукатов',raw:'private'}));
 const data=gameInfoPayload({kind:'selection',rows});
 assert.doesNotMatch(JSON.stringify(data),/private/);
 callback.receive(data);
 assert.equal(element('tips').children.length,4);
 assert.equal(element('tips').children[3].children[0].textContent,'Часть 3');
 assert.equal(element('tips').children[0].children[1].textContent,rows[0].value);
 for(const invalid of [[],[null],rows.concat(rows),[{label:'name',value:{}}]])
   assert.equal(gameInfoPayload({kind:'selection',rows:invalid}),null);
 callback.receive(gameInfoPayload({kind:'resource',category:'Ores',name:'Pyrol'}));
 assert.equal(element('tips').hidden,true);
 assert.equal(element('resource').hidden,false);
});

test('automatic selection cannot reopen after close during bounds request or focus loss while loading',async()=>{
 const {EventEmitter}=require('node:events');
 const source=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
 const body=source.slice(source.indexOf('function hideGameInfoOverlay(){'),source.indexOf('function hideWorldOverlay(){'));
 const bounds={x:-1920,y:40,width:1920,height:1040};
 const payload={kind:'selection',rows:[{label:'Платина',value:'Lith A1'}]};
 const windows=[];let current=()=>Promise.resolve(bounds);
 let scheduled=0;
 class Window extends EventEmitter{
   constructor(options){super();this.options=options;windows.push(this);this.webContents=new EventEmitter();}
   isDestroyed(){return !!this.dead;}
   close(){this.dead=true;}
   showInactive(){this.visible=true;}
   setIgnoreMouseEvents(value){this.ignore=value;}
   setAlwaysOnTop(){return;}
   loadFile(){return Promise.resolve();}
 }
 const ctx={gameInfoGeneration:0,gameInfoPendingAuto:false,gameInfoOverlay:null,gameInfoTimer:null,
   desk:{},guide:{},worldOverlayWindow:null,relicOverlay:null,activeGameBounds:()=>current(),
   gameInfoPayload,screen:{getDisplayNearestPoint:()=>({workArea:bounds}),getCursorScreenPoint:()=>({})},
   BrowserWindow:Window,path,__dirname,app:{},currencyIconUrls:()=>({}),emit:()=>{},
   clearTimeout:()=>{},setTimeout:()=>{scheduled++;return scheduled;}};
 vm.createContext(ctx);vm.runInContext(body,ctx);
 assert.equal((await ctx.showGameInfoOverlay(payload)).ok,false,'renderer may not forge automatic selection');
 let resolve;current=()=>new Promise(r=>resolve=r);
 const pending=ctx.showGameInfoOverlay(payload,{automatic:true});
 assert.equal(ctx.gameInfoPendingAuto,true);
 ctx.hideGameInfoOverlay();resolve(bounds);
 assert.equal((await pending).ok,false);assert.equal(windows.length,0);
 current=()=>Promise.resolve(bounds);
 assert.equal((await ctx.showGameInfoOverlay(payload,{automatic:true})).ok,true);
 const win=windows[0];assert.ok(win.options.x<0);assert.equal(win.ignore,true);
 current=()=>Promise.resolve(null);win.emit('ready-to-show');
 await new Promise(r=>setImmediate(r));assert.equal(win.dead,true);assert.equal(win.visible,undefined);assert.equal(scheduled,0);
 current=()=>Promise.resolve(bounds);
 assert.equal((await ctx.showGameInfoOverlay(payload,{automatic:true})).ok,true);
 const valid=windows[1];valid.emit('ready-to-show');
 await new Promise(r=>setImmediate(r));assert.equal(valid.visible,true);assert.equal(scheduled,1);
 ctx.hideGameInfoOverlay();assert.equal(valid.dead,true);
});
