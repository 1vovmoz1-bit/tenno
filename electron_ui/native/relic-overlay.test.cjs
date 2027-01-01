'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');

function createHarness(){
  const html=fs.readFileSync(path.join(__dirname,'relic-overlay.html'),'utf8');
  const script=html.match(/<script>([\s\S]*?)<\/script>/)?.[1];
  assert.ok(script,'the packaged overlay contains a script');
  assert.equal((html.match(/<article class="reward unresolved">/g)||[]).length,4);
  assert.match(html,/transient=1/,'the overlay must not save its reward art in the disk cache');
  const cards=Array.from({length:4},()=>{
    const image={hidden:true,src:'',removeAttribute(name){if(name==='src')this.src='';}};
    const fallback={hidden:false};
    const fields=new Map([
      ...['.name','.sell','.ducats','.stock','.need'].map(key=>[key,{textContent:''}]),
      ['.currency-platinum',{hidden:true,src:'',removeAttribute(name){if(name==='src')this.src='';}}],
      ['.currency-ducats',{hidden:true,src:'',removeAttribute(name){if(name==='src')this.src='';}}],
      ['.art-img',image],['.art-fallback',fallback],
    ]);
    const css=new Set(['unresolved']);
    return {
      dataset:{},style:{},
      classList:{
        toggle(name,active){if(active)css.add(name);else css.delete(name);},
        contains(name){return css.has(name);},
      },
      querySelector:key=>fields.get(key),
    };
  });
  const status={textContent:''};
  let receive,update,advise;
  vm.runInNewContext(script,{
    document:{querySelectorAll:()=>cards,getElementById:()=>status},
    window:{tradeOverlay:{
      onRelicAdvice:callback=>advise=callback,
      onRelic:callback=>receive=callback,
      onRelicPrice:callback=>update=callback,
    }},
  });
  return {cards,status,receive,update,advise};
}

test('relic overlay keeps four slots and renders transient public item artwork',()=>{
  const {cards,receive}=createHarness();
  receive({matches:[{
    slug:'example_prime_part',name:'Чертёж: Пример Прайм: Система',
    ducats:45,imageKey:'wfm/items/prime_item.png',
    market:{sell:19,buy:12},
  }]});
  const card=cards[0],image=card.querySelector('.art-img');
  assert.equal(card.querySelector('.name').textContent,'Чертёж: Пример Прайм: Система');
  assert.equal(card.querySelector('.sell').textContent,'19');
  assert.equal(card.querySelector('.ducats').textContent,'45');
  assert.match(image.src,/^tenno-image:\/\/asset\/item\?key=wfm%2Fitems%2Fprime_item.png&transient=1$/);
  assert.equal(image.hidden,true,'show fallback glyph until public art loads');
  image.onload();
  assert.equal(image.hidden,false);
  assert.equal(card.querySelector('.art-fallback').hidden,true);
  assert.equal(cards[1].querySelector('.name').textContent,'Не распознано');

  receive({matches:[{slug:'different',name:'No icon',imageKey:'https://example.com/image.png'}]});
  assert.equal(card.querySelector('.art-img').src,'','untrusted URLs must not load');
  assert.equal(card.querySelector('.art-fallback').hidden,false);
});

test('market updates and maximum SELL highlighting ignore missing prices',()=>{
  const {cards,receive,update}=createHarness();
  receive({matches:[
    {slug:'a',name:'A',market:{status:'fresh',sell:19,buy:12},ducats:15},
    {slug:'b',name:'B',market:{status:'fresh',sell:25,buy:null},ducats:45},
  ]});
  assert.equal(cards[1].classList.contains('best'),true);
  assert.equal(cards[0].classList.contains('best'),false);
  assert.equal(cards[1].querySelector('.ducats').textContent,'45');
  update({slug:'unrelated',market:{status:'fresh',sell:999}});
  assert.equal(cards[1].querySelector('.sell').textContent,'25');
  update({slug:'a',market:{status:'fresh',sell:33,buy:18}});
  assert.equal(cards[0].querySelector('.sell').textContent,'33');
  assert.equal(cards[0].querySelector('.sell').textContent,'33');
  assert.equal(cards[0].classList.contains('best'),true);
  assert.equal(cards[1].classList.contains('best'),false);
  update({slug:'b',market:{status:'fresh',sell:33,buy:20}});
  assert.equal(cards[0].classList.contains('best'),false,'ties are not recommendations');
  assert.equal(cards[1].classList.contains('best'),false);
});

test('recommend only a unique fresh positive finite quote for a verified OCR reward',()=>{
  const {cards,receive,update}=createHarness();
  const winners=()=>cards.flatMap((card,i)=>card.classList.contains('best')?[i]:[]);
  const reward=(slug,sell,status,problem)=>({slug,name:slug,market:{sell,status},problem});
  receive({matches:[
    reward('fresh',12,'fresh'),reward('old',90,'stale'),
    reward('invalid',100,'fresh','Нет данных'),reward('unknown',200,undefined),
  ]});
  assert.deepEqual(winners(),[0]);
  assert.equal(cards[1].dataset.stale,'true','preserve the stale marker');
  assert.equal(cards[1].querySelector('.sell').textContent,'90','display but do not recommend cached price');
  update({slug:'old',market:{sell:12,status:'fresh'}});
  assert.deepEqual(winners(),[],'equal fresh prices are not a recommendation');
  update({slug:'old',market:{sell:12,status:'stale'}});
  assert.deepEqual(winners(),[0],'an equal stale price neither wins nor suppresses a valid winner');
  update({slug:'fresh',market:{sell:0,status:'fresh'}});
  assert.deepEqual(winners(),[],'no fresh positive prices');
  receive({matches:[
    reward('known',Infinity,'fresh'),reward('zero',0,'fresh'),
    reward('negative',-1,'fresh'),reward('none',null,'loading'),
  ]});
  assert.deepEqual(winners(),[]);
  receive({matches:[
    reward('dup',20,'fresh'),reward('dup',20,'fresh','Нет данных'),
  ]});
  assert.deepEqual(winners(),[0],'a problematic OCR slot is not eligible even with an identical slug');
  receive({matches:[{nonmarket:true,name:'Форма',market:{sell:99,status:'fresh'}}]});
  assert.deepEqual(winners(),[],'no WFM identifier');
});

test('overlay safely displays unknown rewards and OCR failures',()=>{
  const {cards,status,receive}=createHarness();
  receive({matches:[]});
  assert.match(status.textContent,/НЕТ ПОДТВЕРЖДЁННЫХ/);
  assert.equal(cards[0].querySelector('.name').textContent,'Не распознано');
  receive({matches:[{problem:'Нет совпадений с каталогом'}]});
  assert.equal(cards[0].querySelector('.name').textContent,'Нет совпадений с каталогом');
  assert.equal(cards[0].classList.contains('unresolved'),true);
});

test('unverified captions never leak OCR garbage or invented WFM prices',()=>{
  const {cards,status,receive}=createHarness();
  receive({matches:[
    {name:'Парис Прайм: Рукоять',slug:'paris_prime_handle',
     market:{sell:3,buy:3},ducats:45},
    {raw:'Чертёж Форма',problem:'Нет совпадений с каталогом'},
  ]});
  assert.equal(cards[1].querySelector('.name').textContent,'Нет совпадений с каталогом');
  assert.equal(cards[1].querySelector('.sell').textContent,'—');
  assert.equal(cards[1].querySelector('.ducats').textContent,'—');
  assert.equal(cards[1].classList.contains('unresolved'),true);
  assert.match(status.textContent,/WFM/);
  receive({matches:[{raw:'Чертёж Форма'}]});
  assert.match(status.textContent,/НЕТ ПОДТВЕРЖДЁННЫХ/);
});

test('FHD/QHD reward labels use fixed physical slots; player names are filtered',()=>{
  const {cards,status,receive}=createHarness();
  receive({matches:[
    {slot:3,slug:'part_four',name:'Fourth Prime',market:{sell:30}},
    {slot:0,slug:'part_one',name:'First Prime',market:{sell:15}},
    {slot:1,raw:'Newicrem',problem:'Нет совпадений с каталогом'},
    {slot:2,raw:'Чертёж Форма'},
  ]});
  assert.equal(cards[0].querySelector('.name').textContent,'First Prime');
  assert.equal(cards[1].querySelector('.name').textContent,'Нет совпадений с каталогом');
  assert.equal(cards[2].querySelector('.name').textContent,'Не распознано');
  assert.equal(cards[3].querySelector('.name').textContent,'Fourth Prime');
  assert.match(status.textContent,/WFM/);
});

test('game reward overlay exposes close-on-scene-exit lifecycle',()=>{
  const main=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
  assert.match(main,/function hideRelicOverlay\(\)/);
  assert.match(main,/event\.event==='relic_closed'/);
  assert.match(main,/hideRelicOverlay\(\)/);
  assert.match(main,/relicLayout\(payload\.geometry/);
});


// The overlay's four fixed visual slots contain ONLY the two requested values.
test('two larger icon values, no BUY/number labels and Noto serif styling',()=>{
  const html=fs.readFileSync(path.join(__dirname,'relic-overlay.html'),'utf8');
  const cells=html.match(/<article class="reward unresolved">[\s\S]*?<\/article>/g)||[];
  assert.equal(cells.length,4);
  for(const cell of cells){
    assert.match(cell,/class="currency-icon currency-platinum"/);
    assert.match(cell,/class="currency-icon currency-ducats"/);
    assert.match(cell,/class="sell"/);
    assert.match(cell,/class="ducats"/);
    assert.doesNotMatch(cell,/\bBUY\b|\bSELL\b|ДУКАТЫ|\d\d \/ НАГРАДА|class="number"|class="rank"/);
  }
  assert.match(html,/font-family:'Noto Serif Display'/);
  assert.match(html,/grid-template-columns:minmax\(0,1fr\) minmax\(0,1fr\)/);
});

test('only trusted local PNG currency paths are used',()=>{
  const {cards,receive}=createHarness();
  receive({currencyIcons:{
    platinum:'file:///C:/Tenno%20Trade/resources/app.asar/dist/wukong/ui/platinum.png',
    ducats:'file:///C:/Tenno%20Trade/resources/app.asar/dist/wukong/ui/ducats.png',
  },matches:[{slug:'jahu',name:'Джаху',market:{sell:8},ducats:15}]});
  assert.equal(cards[0].querySelector('.currency-platinum').hidden,false);
  assert.equal(cards[0].querySelector('.currency-ducats').hidden,false);
  assert.equal(cards[0].querySelector('.currency-platinum').src,
    'file:///C:/Tenno%20Trade/resources/app.asar/dist/wukong/ui/platinum.png');
  assert.equal(cards[0].querySelector('.sell').textContent,'8');
  assert.equal(cards[0].querySelector('.ducats').textContent,'15');
  receive({currencyIcons:{platinum:'https://example.com/attack.png',ducats:'file:///C:/fake.png'},matches:[]});
  assert.equal(cards[0].querySelector('.currency-platinum').hidden,true);
  assert.equal(cards[0].querySelector('.currency-ducats').hidden,true);
});

test('pending reward screen appears before market/OCR results',()=>{
  const {cards,status,receive}=createHarness();
  receive({pending:true,matches:[]});
  assert.match(status.textContent,/РАСПОЗНАВАНИЕ/);
  assert.equal(cards[0].querySelector('.name').textContent,'Распознаю награду…');
  receive({matches:[{slot:0,slug:'verified',name:'Калибан Прайм: Каркас',ducats:45,market:{sell:15}}]});
  assert.equal(cards[0].querySelector('.name').textContent,'Калибан Прайм: Каркас');
  assert.equal(cards[0].querySelector('.sell').textContent,'15');
});

test('pending and recognized events reuse one Electron window',()=>{
  const main=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
  assert.match(main,/if\(relicOverlay && !relicOverlay\.isDestroyed\(\)\)/);
  assert.match(main,/relicOverlay\.webContents\.send\('relic-rewards',state\)/);
});

const {relicLayout,relicSession}=require('./relic-layout.cjs');

test('client pixel centres survive offset, secondary monitor and DPI conversion',()=>{
  for(const [width,height] of [[1920,1080],[2560,1440]]){
    for(const scale of [1,1.25])for(const count of [1,2,3,4]){
      const client={x:-width+50,y:80,width,height};
      const slots=Array.from({length:count},(_,slot)=>({
        slot,x:width/2+(slot-(count-1)/2)*height*.253,y:height*.488,
      }));
      const area={x:-2200,y:64,width:width/scale,height:height/scale};
      const result=relicLayout({client,slots},box=>{assert.deepEqual(box,client);return area;});
      assert.equal(result.cards.length,count);
      assert.equal(result.bounds.y,area.y+Math.round(slots[0].y/scale));
      result.cards.forEach((card,i)=>{
        const center=result.bounds.x+card.left+card.width/2;
        assert.ok(Math.abs(center-area.x-slots[i].x/scale)<=1);
        assert.ok(i===0 || result.cards[i-1].left+result.cards[i-1].width<card.left);
      });
    }
  }
  assert.equal(relicLayout({client:null},()=>{}),null);
});

test('one opening owns pending, partial result, updates and closure',()=>{
  const {cards,receive,update,status}=createHarness();
  const session=relicSession();
  const placement=[0,1,2].map(slot=>({slot,left:300*slot+4,width:292}));
  const start={opening_id:'one',pending:true,placement,matches:[]};
  const done={...start,pending:false,matches:[
    {slot:0,slug:'part',name:'Первая',market:{sell:13}},
    {slot:1,problem:'Не распознано'},
    {slot:2,slug:'part',name:'Третья',market:{sell:13}}]};
  assert.equal(session.accept(done),false);
  assert.ok(session.accept(start));receive(start);
  assert.match(status.textContent,/РАСПОЗНАВАНИЕ/);
  assert.equal(cards[3].hidden,true);
  assert.ok(session.accept(done));receive(done);
  assert.equal(cards[2].style.left,'604px');
  assert.match(status.textContent,/2 \/ 3/);
  assert.equal(cards[1].querySelector('.sell').textContent,'—');
  session.close();
  assert.equal(session.accept(done),false);
  const next={...start,opening_id:'two',placement:placement.slice(0,2)};
  assert.ok(session.accept(next));receive(next);
  assert.equal(session.matches('one'),false);
  assert.equal(session.accept(done),false);
  receive({...next,pending:false,matches:[done.matches[0],{slot:1,nonmarket:true,name:'Чертёж Формы'}]});
  update({opening_id:'one',slug:'part',market:{sell:111}});
  assert.equal(cards[0].querySelector('.sell').textContent,'13');
  assert.equal(cards[1].querySelector('.name').textContent,'Чертёж Формы');
  assert.equal(cards[1].querySelector('.sell').textContent,'—');
  assert.equal(cards[2].hidden,true);
  update({opening_id:'two',slug:'part',market:{sell:18}});
  assert.equal(cards[0].querySelector('.sell').textContent,'18');
});

test('pending, first useful paint, one click-through window and late OCR after close',()=>{
  const {EventEmitter}=require('node:events');
  const src=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
  const windows=[],errors=[];
  const ui=createHarness();
  class Overlay extends EventEmitter{
    constructor(options){
      super();
      this.options=options;
      this.webContents=new EventEmitter();
      this.webContents.isLoading=()=>this.loading;
      this.webContents.send=(channel,payload)=>{
        assert.equal(channel,'relic-rewards');
        ui.receive(payload);
      };
      this.loading=true;
      windows.push(this);
    }
    loadFile(){return Promise.resolve();}
    setBounds(box){this.bounds=box;}
    setAlwaysOnTop(){}
    setIgnoreMouseEvents(value){this.clickThrough=value;}
    showInactive(){this.visible=true;}
    isDestroyed(){return this.closed;}
    close(){this.closed=true;}
  }
  const ctx={relicOverlay:null,relicOverlayState:null,relicOverlayTimer:null,
    rewardSession:relicSession(),relicLayout,screen:{screenToDipRect:(_,box)=>box},
    path,__dirname,app:{isPackaged:true},currencyIconUrls:()=>({}),BrowserWindow:Overlay,
    emit:(...values)=>errors.push(values),setTimeout:()=>1,clearTimeout(){}};
  vm.runInNewContext(src.slice(src.indexOf('function hideRelicOverlay()'),src.indexOf('function alertTrade(')),ctx);
  const event={opening_id:'test',geometry:{client:{x:-1920,y:80,width:1920,height:1080},
    slots:[{slot:0,x:960,y:540}]},matches:[],pending:true};
  ctx.showRelicOverlay(event);
  const win=windows[0];
  assert.equal(win.options.focusable,false);
  assert.equal(win.clickThrough,true);
  assert.ok(win.options.x<0);
  const done={...event,pending:false,matches:[{slot:0,name:'Награда',slug:'part',market:{status:'fresh',sell:13}}]};
  ctx.showRelicOverlay(done);
  win.loading=false;
  win.webContents.emit('did-finish-load');
  win.emit('ready-to-show');
  assert.equal(win.visible,true);
  assert.equal(ui.cards[0].querySelector('.sell').textContent,'13');
  assert.equal(ui.cards[0].classList.contains('best'),true);
  assert.equal(ui.cards[1].hidden,true);
  ctx.hideRelicOverlay();
  ctx.showRelicOverlay(done);
  assert.equal(win.closed,true);
  assert.equal(windows.length,1);
  assert.deepEqual(errors,[]);
});

test('recognized Requiem slugs use local runes and clear between openings',()=>{
  const {cards,receive}=createHarness();
  const img=cards[0].querySelector('.art-img');
  receive({matches:[{slug:'lohk',name:'Лок'}]});
  assert.equal(img.src,'../dist/relic-art/rune-lohk.svg');
  img.onload();
  assert.equal(img.hidden,false);
  receive({matches:[{slug:'../lohk'}]});
  assert.equal(img.src,'');
  assert.equal(img.hidden,true);
});

test('four RU slots keep goals separate from prices and reject late stock',()=>{
  const {cards,receive,advise}=createHarness();
  const matches=[0,1,2,3].map(slot=>({slug:'part'+slot,name:'Система '+slot,slot,market:{sell:slot+1,status:'fresh'}}));
  receive({opening_id:'A',matches:matches.slice().reverse()});
  advise({opening_id:'A',matches:matches.map(m=>({...m,advice:{owned:m.slot,have:2,total:4,reason:m.slot===0?'Висп':''}}))});
  cards.forEach((card,i)=>{
    assert.equal(card.querySelector('.stock').textContent,'×'+i+' · Сет 2/4');
    assert.equal(card.querySelector('.need').textContent,i===0?'★ Висп':'');
    assert.equal(card.classList.contains('best'),i===3);
  });
  receive({opening_id:'B',matches:matches.slice(0,1)});
  advise({opening_id:'A',matches:[{slug:'part0',advice:{reason:'Висп'}}]});
  assert.equal(cards[0].querySelector('.need').textContent,'');
  assert.equal(cards[0].querySelector('.stock').textContent,'×— · Сет —');
  assert.equal(cards[3].hidden,true);
});
