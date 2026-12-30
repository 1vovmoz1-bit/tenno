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
   if(!elements.has(id))elements.set(id,{textContent:'',hidden:false,src:''});
   return elements.get(id);
 }
 const script=html.match(/<script>([\s\S]*?)<\/script>/)?.[1];
 assert.ok(script);
 vm.runInNewContext(script,{window:{tradeOverlay:{onGameInfo(fn){callback.receive=fn;}}},document:{getElementById:element}});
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
