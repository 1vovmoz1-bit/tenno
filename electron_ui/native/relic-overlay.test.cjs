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
      ...['.name','.sell','.ducats'].map(key=>[key,{textContent:''}]),
      ['.currency-platinum',{hidden:true,src:'',removeAttribute(name){if(name==='src')this.src='';}}],
      ['.currency-ducats',{hidden:true,src:'',removeAttribute(name){if(name==='src')this.src='';}}],
      ['.art-img',image],['.art-fallback',fallback],
    ]);
    const css=new Set(['unresolved']);
    return {
      dataset:{},
      classList:{
        toggle(name,active){if(active)css.add(name);else css.delete(name);},
        contains(name){return css.has(name);},
      },
      querySelector:key=>fields.get(key),
    };
  });
  const status={textContent:''};
  let receive,update;
  vm.runInNewContext(script,{
    document:{querySelectorAll:()=>cards,getElementById:()=>status},
    window:{tradeOverlay:{
      onRelic:callback=>receive=callback,
      onRelicPrice:callback=>update=callback,
    }},
  });
  return {cards,status,receive,update};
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
    {slug:'a',name:'A',market:{sell:19,buy:12},ducats:15},
    {slug:'b',name:'B',market:{sell:25,buy:null},ducats:45},
  ]});
  assert.equal(cards[1].classList.contains('best'),true);
  assert.equal(cards[0].classList.contains('best'),false);
  assert.equal(cards[1].querySelector('.ducats').textContent,'45');
  update({slug:'unrelated',market:{sell:999}});
  assert.equal(cards[1].querySelector('.sell').textContent,'25');
  update({slug:'a',market:{sell:33,buy:18}});
  assert.equal(cards[0].querySelector('.sell').textContent,'33');
  assert.equal(cards[0].querySelector('.sell').textContent,'33');
  assert.equal(cards[0].classList.contains('best'),true);
  assert.equal(cards[1].classList.contains('best'),false);
  update({slug:'b',market:{sell:33,buy:20}});
  assert.equal(cards[0].classList.contains('best'),false,'ties are not recommendations');
  assert.equal(cards[1].classList.contains('best'),false);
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
  assert.match(main,/area\.height\*\.51/);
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
