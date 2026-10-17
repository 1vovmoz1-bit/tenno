'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');

// Exercise the actual packaged HTML script without starting Electron.
test('relic overlay renders four choices and updates WFM prices safely',()=>{
  const html=fs.readFileSync(path.join(__dirname,'relic-overlay.html'),'utf8');
  const script=html.match(/<script>([\s\S]*?)<\/script>/)?.[1];
  assert.ok(script,'overlay script exists');
  const elements=Array.from({length:4},()=>{
    const fields=new Map(['.name','.sell','.buy','.ducats'].map(k=>[k,{textContent:''}]));
    return {dataset:{},querySelector:key=>fields.get(key)};
  });
  const status={textContent:''};
  let receive,update;
  vm.runInNewContext(script,{
    document:{
      querySelectorAll:()=>elements,
      getElementById:()=>status,
    },
    window:{tradeOverlay:{
      onRelic:cb=>{receive=cb;},
      onRelicPrice:cb=>{update=cb;},
    }},
  });
  receive({matches:[{
    slug:'example_part',name:'Пример награды',ducats:45,
    market:{sell:19,buy:12},
  }]});
  assert.equal(elements[0].querySelector('.name').textContent,'Пример награды');
  assert.equal(elements[0].querySelector('.sell').textContent,'19');
  assert.equal(elements[0].querySelector('.ducats').textContent,'45');
  assert.equal(elements[1].querySelector('.name').textContent,'Не распознано');
  update({slug:'wrong_item',market:{sell:999}});
  assert.equal(elements[0].querySelector('.sell').textContent,'19');
  update({slug:'example_part',market:{sell:21,buy:11}});
  assert.equal(elements[0].querySelector('.sell').textContent,'21');
  assert.equal(elements[0].querySelector('.buy').textContent,'11');
  receive({matches:[]});
  assert.match(status.textContent,/Не распознано/);
});
