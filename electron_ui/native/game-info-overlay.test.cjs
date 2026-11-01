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

test('order overlay validates type, price and stock without allowing actions',()=>{
 const original={kind:'order',name:'Джаху',type:'sell',price:8,quantity:4,visible:false,id:'secret'};
 const clean=gameInfoPayload(original);
 assert.deepEqual(clean,{kind:'order',name:'Джаху',type:'sell',price:8,quantity:4,visible:false});
 for(const invalid of [{...original,price:0},{...original,price:NaN},
   {...original,quantity:0},{...original,type:'delete'}, {...original,name:''}]){
   assert.equal(gameInfoPayload(invalid),null);
 }
});

test('game overlay uses trusted textContent and icon path, never order POSTs',()=>{
 const html=fs.readFileSync(path.join(__dirname,'game-info-overlay.html'),'utf8');
 const callback={};const elements=new Map();
 function element(id){
   if(!elements.has(id))elements.set(id,{textContent:'',hidden:false,src:''});
   return elements.get(id);
 }
 const script=html.match(/<script>([\s\S]*?)<\/script>/)?.[1];
 assert.ok(script);
 vm.runInNewContext(script,{window:{tradeOverlay:{onGameInfo(fn){callback.receive=fn;}}},document:{getElementById:element}});
 callback.receive(gameInfoPayload({kind:'resource',category:'Fish',name:'<script>alert(1)</script>',zone:'Цетус',habitat:'Море',bait:'',equipment:'Копьё'}));
 assert.match(element('name').textContent,/script/);
 assert.equal(element('money').hidden,true);
 callback.receive({...gameInfoPayload({kind:'order',name:'Мод',type:'buy',price:12,quantity:2}),
   currencyIcons:{platinum:'file:///C:/Tenno/dist/wukong/ui/platinum.png'}});
 assert.equal(element('name').textContent,'Мод');
 assert.equal(element('price').textContent,'12');
 assert.equal(element('money').hidden,false);
 assert.match(element('icon').src,/platinum\.png$/);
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
 assert.match(ui,/kind:'order'/);
});
