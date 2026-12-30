'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {EventEmitter}=require('node:events');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {GuideWindow,guideBounds,publicCatalog,allowedGuideLink}=require('./guide-window.cjs');
const {loadHotkey,saveHotkey,normalizeHotkey,rebindHotkey}=require('./world-overlay-utils.cjs');
const rect={x:-2240,y:100,width:1920,height:1080};
function fixture({foreground=async()=>rect,load=async()=>{}}={}){
  const created=[];
  class Window extends EventEmitter{
    constructor(options){super();this.options=options;this.webContents=new EventEmitter();
      this.webContents.setWindowOpenHandler=fn=>{this.open=fn;};created.push(this);}
    setAlwaysOnTop(){} isDestroyed(){return !!this.destroyed;}
    setBounds(rect){this.bounds=rect;} show(){this.visible=true;} focus(){this.focused=true;}
    close(){this.destroyed=true;this.emit('closed');}
  }
  const guide=new GuideWindow({BrowserWindow:Window,foreground,toDip:r=>({x:r.x/1.25,y:r.y/1.25,width:r.width/1.25,height:r.height/1.25}),load,openLink:async()=>{},onError:assert.fail});
  return {guide,created};
}
test('guide on secondary 125% display uses client DIP bounds and independent focusable window',async()=>{
  const {guide,created}=fixture();
  await guide.toggle();
  const [win]=created;
  assert.equal(win.options.webPreferences.sandbox,true);
  assert.deepEqual(win.bounds,{x:-1414,y:275,width:780,height:475});
  assert.equal(win.focused,true);assert.equal(guide.owns(win.webContents),true);
  assert.equal(guide.owns({}),false);
  await guide.toggle();assert.equal(win.isDestroyed(),true);
  await guide.toggle();assert.equal(created.length,2);
  created[1].emit('blur');assert.equal(guide.win,null);
  assert.deepEqual(guideBounds({x:20,y:10,width:500,height:300}),{x:20,y:10,width:500,height:300});
});
test('outside game shortcut, Alt+Tab during load and repeated pending shortcut never steal focus',async()=>{
  const absent=fixture({foreground:async()=>null});await absent.guide.toggle();assert.equal(absent.created.length,0);
  let foreground=rect,finish;
  const {guide,created}=fixture({foreground:async()=>foreground,load:()=>new Promise(resolve=>{finish=resolve;})});
  const first=guide.toggle();await new Promise(setImmediate);foreground=null;finish();await first;
  assert.equal(created[0].visible,undefined);assert.equal(created[0].isDestroyed(),true);
  foreground=rect;
  const pending=guide.toggle();await new Promise(setImmediate);await guide.toggle();finish();await pending;
  assert.equal(created[1].visible,undefined);assert.equal(guide.win,null);
});
test('guide exposes only catalog display fields and read-only public links',()=>{
  const row=publicCatalog({items:[{ref:'guide:norg',name:'Norg',xp:950,owned:true,token:'secret'}]}).items[0];
  assert.deepEqual(row,{ref:'guide:norg',name:'Norg'});
  assert.equal(allowedGuideLink('https://wiki.warframe.com/w/Norg'),true);
  assert.equal(allowedGuideLink('https://warframe.market/items/norg'),true);
  for(const unsafe of ['file:///x','https://wiki.warframe.com.evil/w/Norg','https://warframe.market/orders','https://u@wiki.warframe.com/w/Norg'])
    assert.equal(allowedGuideLink(unsafe),false);
});
test('guide key persists independently, spelling and modifier order cannot bypass conflicts',()=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'guide-key-'));
  try{
    saveHotkey(dir,'Control+Shift+F9',true);
    saveHotkey(dir,'Control+Shift+O');
    assert.equal(loadHotkey(dir,true),'Control+Shift+F9');assert.equal(loadHotkey(dir),'Control+Shift+O');
    assert.equal(normalizeHotkey('Shift+Ctrl+o'),loadHotkey(dir));
    assert.equal(normalizeHotkey('Shift+Ctrl+R'),'Control+Shift+R');
    assert.equal(normalizeHotkey('Control+Shift+Shift+G'),'');
  }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
test('main and overlay use bilingual partial search, category and location filtering',async()=>{
  const {searchCatalog}=await import('../src/catalog-search.mjs');
  const fish={category:'Fish',name:'Norg',search_alias:'Норг',zone:'Равнины Эйдолона'};
  const weapon={category:'Primary',name:'Braton',name_ru:'Брэйтон'};
  for(const query of ['Norg','норГ','нор','org','эйдолона'])assert.deepEqual(searchCatalog([weapon,fish],query,'all'),[fish]);
  assert.deepEqual(searchCatalog([fish,weapon],'бРэЙ','Primary'),[weapon]);
  assert.deepEqual(searchCatalog([fish,weapon],'Norg','Gems'),[]);
});
test('conflicts and persistence failures leave the active accelerator registered',()=>{
  const keys=new Set(['Control+Shift+G','Control+Shift+O','Control+Shift+F8']);
  const config={old:'Control+Shift+G',other:['Control+Shift+O','Control+Shift+R'],active:true,
    register:key=>{if(keys.has(key))return false;keys.add(key);return true;},save:()=>{},unregister:key=>keys.delete(key)};
  for(const value of ['Shift+Ctrl+o','Ctrl+Shift+R','Ctrl+Shift+F8']){
    assert.equal(rebindHotkey({...config,value}).ok,false);
    assert.ok(keys.has(config.old));
  }
  const value='Ctrl+Shift+T';
  assert.equal(rebindHotkey({...config,value,save:()=>{throw Error('full');}}).ok,false);
  assert.ok(keys.has(config.old));assert.ok(!keys.has('Control+Shift+T'));
  assert.equal(rebindHotkey({...config,value}).ok,true);
  assert.ok(!keys.has(config.old));assert.ok(keys.has('Control+Shift+T'));assert.ok(keys.has(config.other[0]));
});

test('guide revisions share only compatible reads, failures can retry, unknown revisions cannot clear rows',async()=>{
  const {createGuideReader}=require('./guide-window.cjs');
  const a='a'.repeat(32), b='b'.repeat(32), requests=[];
  const read=createGuideReader({request:(command,args)=>new Promise((resolve,reject)=>requests.push({command,args,resolve,reject}))});
  const first=read(false,a), same=read(false,a), other=read(false,b);
  assert.equal(requests.length,1);assert.deepEqual(requests[0].args,{local_only:false,guide_only:true,known_revision:a});
  requests[0].resolve({revision:a,unchanged:true,stale:['Fish']});
  assert.deepEqual(await first,{revision:a,unchanged:true,stale:['Fish'],failed:[]});await same;
  assert.equal(requests.length,2);
  requests[1].resolve({revision:a,unchanged:true});
  await assert.rejects(other,/Invalid guide/);
  const retry=read(true,'not-a-revision');
  assert.equal(requests[2].args.known_revision,'');
  requests[2].resolve({items:[{name:'Жезл'}],revision:a});
  assert.deepEqual((await retry).items,[{name:'Жезл'}]);
});
test('guide-only relic search and bounded read-only reward request',async()=>{
  const {guideCategories,categories,searchCatalog}=await import('../src/catalog-search.mjs');
  assert.ok(guideCategories.some(([key])=>key==='Relics'));
  assert.ok(!categories.some(([key])=>key==='Relics'));
  const relic={category:'Relics',name:'Requiem Eterna',name_ru:'Реквием Этерна',
    search_alias:'Реликвия Реквием Этерна Requiem Eterna Relic'};
  const lith={category:'Relics',name:'Lith A1',name_ru:'Лит A1'};
  assert.deepEqual(searchCatalog([lith,relic],'Лит А1','all'),[lith]);
  for(const term of ['Этерна','requiem','Requiem Eterna Relic','Реликвия Реквием Этерна'])
    assert.deepEqual(searchCatalog([relic],term,'Relics'),[relic]);
  const {readGuideRelic}=require('./guide-window.cjs');
  const calls=[];
  const engine={request:async(cmd,args)=>{calls.push([cmd,args]);return {tables:[],owned:3};}};
  for(const name of ['../Lith A1','Requiem IX',null, ['Lith A1']])
    await assert.rejects(readGuideRelic(engine,name));
  assert.deepEqual(await readGuideRelic(engine,relic.name),{tables:[]});
  assert.deepEqual(calls,[['item_database',{guide_only:true,guide_relic:relic.name}]]);
});
