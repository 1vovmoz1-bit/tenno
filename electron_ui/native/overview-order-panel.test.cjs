'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');

const ui=path.resolve(__dirname,'..');
const source=fs.readFileSync(path.join(ui,'src/App.svelte'),'utf8');
const styles=fs.readFileSync(path.join(ui,'src/theme.css'),'utf8');
const overview=source.slice(source.indexOf('<div class="command-columns">'),source.indexOf("{:else if page==='Инвентарь'}"));

function harness(){
  const start=source.indexOf('  function pickOrder(o){');
  const end=source.indexOf('  async function plan(kind)',start);
  assert.ok(start>=0&&end>start);
  const functions=source.slice(start,end);
  return new Function(`
    let selectedOrder=null,quantity=1,platinum=1,confirmed='pending';
    let orderDetailMode='market',overviewOrderOpen=false,overviewOrderMode='details',busy='';
    let orderMarketGeneration=0,orderMarket=null,orderMarketError='',orderMarketLoading=false;
    const isDesktop=()=>false; // Unit-test panel switching without real Electron IPC.
    ${functions}
    return {
      showOverviewOrder,clickOverviewOrder,closeOverviewOrder,
      state:()=>({selectedOrder,quantity,platinum,confirmed,overviewOrderOpen,overviewOrderMode}),
      setBusy:value=>{busy=value},setConfirmed:value=>{confirmed=value}
    };
  `)();
}

test('closed panel ignores a single click; double click opens; open panel switches on one click',()=>{
  const ui=harness();
  const a={id:'a',name:'Khra Canticle',quantity:2,platinum:35};
  const b={id:'b',name:'Vome Invocation',quantity:1,platinum:65};
  ui.clickOverviewOrder(a);
  assert.equal(ui.state().overviewOrderOpen,false);
  assert.equal(ui.state().selectedOrder,null);
  ui.showOverviewOrder(a);
  assert.equal(ui.state().overviewOrderOpen,true);
  assert.equal(ui.state().selectedOrder.id,'a');
  assert.equal(ui.state().quantity,2);
  assert.equal(ui.state().platinum,35);
  ui.setConfirmed('delete');
  ui.clickOverviewOrder(b);
  assert.equal(ui.state().selectedOrder.id,'b');
  assert.equal(ui.state().confirmed,'');
  assert.equal(ui.state().quantity,1);
  assert.equal(ui.state().platinum,65);
  ui.closeOverviewOrder();
  assert.equal(ui.state().overviewOrderOpen,false);
  ui.clickOverviewOrder(a);
  assert.equal(ui.state().overviewOrderOpen,false);
  ui.showOverviewOrder(a);
  assert.equal(ui.state().selectedOrder.id,'a');
});

test('busy WFM action blocks item changes',()=>{
  const ui=harness();
  ui.showOverviewOrder({id:'one',platinum:20,quantity:1});
  ui.setBusy('WFM update');
  ui.clickOverviewOrder({id:'two',platinum:40,quantity:2});
  assert.equal(ui.state().selectedOrder.id,'one');
});

test('overview table uses a double click to open, then single click to switch, never navigates to orders page',()=>{
  assert.match(overview,/onclick=\{\(\)=>clickOverviewOrder\(o\)\}\s+ondblclick=\{\(\)=>showOverviewOrder\(o\)\}/);
  assert.match(overview,/onkeydown=\{e=>\{if\(e\.key==='Enter'/);
  assert.match(overview,/class:overview-order-active=\{overviewOrderOpen&&selectedOrder\?\.id===o\.id\}/);
  assert.doesNotMatch(overview,/await choosePage\('Мои ордера'\);pickOrder/);
  assert.match(overview,/\{#if overviewOrderOpen && selectedOrder\}/);
  assert.match(overview,/\{#key selectedOrder\.id\}/);
  assert.match(overview,/onclick=\{closeOverviewOrder\}/);
});

test('mini panel preserves the four cycle icons, and uses existing confirmed WFM actions',()=>{
  for(const key of ['earth','cetus','vallis','cambion'])assert.match(fs.readFileSync(path.join(__dirname,'../src/worldstate-view.mjs'),'utf8'),new RegExp(`key:'${key}'`));
  assert.match(overview,/\{:else\}\s*<section class="command-panel cycles-preview">/);
  assert.match(overview,/class="cycle-icon" src=\{cycle\.icon\}/);
  for(const action of ['update','close','delete']){
    assert.match(overview,new RegExp(`orderAction\\('${action}'\\)`));
  }
  assert.match(source,/if\(confirmed!==action\)/);
  assert.match(source,/if\(overviewOrderOpen&&!selectedOrder\)closeOverviewOrder\(\)/);
});

test('250ms CSS-only panel animation and readable responsive details',()=>{
  assert.match(styles,/\.overview-order-enter\{animation:overview-order-enter 250ms/);
  assert.match(styles,/@keyframes overview-order-enter/);
  assert.match(styles,/@media\(prefers-reduced-motion:reduce\)\{\.wukong-overview \.overview-order-enter\{animation:none\}/);
  assert.match(styles,/\.overview-order-identity>strong\{[^}]*font-size:18px/);
  assert.match(styles,/\.overview-order-panel\{[^}]*max-height:440px/);
});
