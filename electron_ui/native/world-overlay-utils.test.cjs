'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {DEFAULT,validHotkey,loadHotkey,saveHotkey,safeWorldOverlay}=require('./world-overlay-utils.cjs');
test('overlay hotkey is configurable and persists, scan key can be reassigned independently',()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'tenno-hotkey-'));
 try{
  assert.equal(loadHotkey(dir),DEFAULT);
  for(const invalid of ['F8','Alt+F4','Control+O','',null,'Control+Shift+1'])assert.equal(validHotkey(invalid),false);
  assert.equal(validHotkey('Control+Shift+O'),true);
  assert.equal(validHotkey('Control+Shift+F10'),true);
  saveHotkey(dir,'Control+Shift+F10');
  assert.equal(loadHotkey(dir),'Control+Shift+F10');
  assert.equal(loadHotkey(dir,'ocr'),'Control+Shift+R');
  saveHotkey(dir,'Control+Shift+Y','ocr');
  saveHotkey(dir,'Control+Shift+R');
  assert.equal(loadHotkey(dir,'ocr'),'Control+Shift+Y');
  assert.equal(loadHotkey(dir),'Control+Shift+R');
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
test('five-second overlay presents only server deadlines and prioritized fissures',()=>{
 const now=1900000000;
 const data=safeWorldOverlay({cycles:[
   {key:'earth',name:'Earth',state:'День',expiry:now+120},
   {key:'cetus',state:'Ночь',expiry:now-1},
   {key:'fake',expiry:now+400}
 ],fissures:[
   {tier:'Лит',expiry:now+50},
   {tier:'Омния',mission:'Survival',node:'Lua',expiry:now+400,is_hard:false},
   {tier:'Реквием',mission:'Spy',node:'Kuva',expiry:now+500,is_hard:true},
   {tier:'Реквием',mission:'Defense',node:'Kuva',expiry:now+300},
   {tier:'Омния',mission:'Spy',node:'Pluto',expiry:now-1},
 ]},now);
 assert.deepEqual(data.fissures.map(x=>x.tier),['Реквием','Реквием','Омния']);
 assert.deepEqual(data.fissures.map(x=>x.mode),['—','Сталь','Обычная'].sort((a,b)=>0)); // checked below by source
 assert.equal(data.fissures[0].expiry,now+300);
 assert.equal(data.fissures[1].mode,'Сталь');
 assert.equal(data.cycles.find(x=>x.key==='cetus').expiry,null);
 assert.equal(data.cycles.some(x=>x.key==='fake'),false);
 const html=fs.readFileSync(path.join(__dirname,'world-overlay.html'),'utf8');
 const main=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
 assert.match(main,/worldOverlayTimer=setTimeout\(\(\)=>\{if\(worldOverlayWindow===win\)hideWorldOverlay\(\);\},5000\)/);
 assert.match(main,/setIgnoreMouseEvents\(true,\{forward:true\}\)/);
 assert.doesNotMatch(html,/fetch\(|\.play\(/);
});
test('expired or missing deadlines never preserve a claimed current phase',()=>{
  const now=1900000000;
  for(const expiry of [now-1,now,null,undefined,'broken',Infinity]){
    const [cycle]=safeWorldOverlay({cycles:[{key:'earth',state:'День',expiry}]},now).cycles;
    assert.equal(cycle.expiry,null);
    assert.equal(cycle.state,'Неизвестно');
  }
  const [fresh]=safeWorldOverlay({cycles:[{key:'earth',state:'Ночь',expiry:now+5}]},now).cycles;
  assert.equal(fresh.state,'Ночь');
  const [unverified]=safeWorldOverlay({cycles:[{key:'cambion',state:'Нет данных',expiry:now+5}]},now).cycles;
  assert.equal(unverified.expiry,null);
});
test('a cycle and fissure expiring while visible lose their phase and row',()=>{
 const script=fs.readFileSync(path.join(__dirname,'world-overlay.html'),'utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
 let receive,tick,ms=1900000000250;
 function node(){
   return {children:[],classList:{add(){}},get childElementCount(){return this.children.length;},
     append(...items){this.children.push(...items);for(const item of items)item.parent=this;},
     prepend(item){this.children.unshift(item);},replaceChildren(){this.children=[];},
     remove(){this.parent.children.splice(this.parent.children.indexOf(this),1);}};
 }
 const nodes={cycles:node(),fissures:node(),columns:node()};
 require('node:vm').runInNewContext(script,{
   Date:{now:()=>ms},window:{tradeOverlay:{onGameInfo:fn=>{receive=fn;}}},
   document:{getElementById:id=>nodes[id],createElement:node},
   setTimeout(fn,delay){tick=()=>{ms+=delay;fn();};},clearTimeout(){}
 });
 const expiry=Math.floor(ms/1000)+1;
 receive({kind:'world',...safeWorldOverlay({cycles:[{key:'earth',state:'День',expiry}],
   fissures:[{tier:'Омния',expiry}]},expiry-1)});
 const [,phase,time]=nodes.cycles.children[0].children;
 assert.equal(phase.textContent,'День');
 assert.equal(nodes.fissures.children[0].className,'fissure');
 tick();
 assert.equal(phase.textContent,'Неизвестно');
 assert.equal(time.textContent,'—');
 assert.equal(nodes.fissures.children[0].className,'empty');
 assert.equal(nodes.columns.hidden,true);
});
