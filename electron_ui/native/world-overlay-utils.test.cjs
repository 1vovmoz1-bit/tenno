'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {DEFAULT,validHotkey,loadHotkey,saveHotkey,safeWorldOverlay}=require('./world-overlay-utils.cjs');
test('overlay hotkey is configurable and persists, reserved scan remains untouched',()=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'tenno-hotkey-'));
 try{
  assert.equal(loadHotkey(dir),DEFAULT);
  for(const invalid of ['Control+Shift+R','F8','Alt+F4','Control+O','',null,'Control+Shift+1'])assert.equal(validHotkey(invalid),false);
  assert.equal(validHotkey('Control+Shift+O'),true);
  assert.equal(validHotkey('Control+Shift+F10'),true);
  saveHotkey(dir,'Control+Shift+F10');
  assert.equal(loadHotkey(dir),'Control+Shift+F10');
  assert.throws(()=>saveHotkey(dir,'Control+Shift+R'));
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
