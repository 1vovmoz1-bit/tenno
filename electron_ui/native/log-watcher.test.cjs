const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const os=require('node:os');
const {TradeLogWatcher,incoming}=require('./log-watcher.cjs');
const line=(sender='Buyer')=>`123 Chat [Info]: @From ${sender} : Hi! I want to buy: Mesa Prime Blueprint for 20 platinum. (warframe.market)\n`;

test('signed incoming only, no outgoing or ordinary DMs',()=>{
  assert.equal(incoming(line().trim()).sender,'Buyer');
  assert.equal(incoming('IRC out: PRIVMSG Buyer : I want to buy: Mesa Prime Blueprint for 20 platinum (warframe.market)'),null);
  assert.equal(incoming('123 @From Friend : Привет'),null);
  assert.equal(incoming('ChatRedux::AddTab: Adding tab with channel name: FBuyer to index 4'),null);
});
test('appended trade is detected once; duplicate cooldown and status work',()=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'tt-monitor-'));
  try{
    const file=path.join(dir,'EE.log');fs.writeFileSync(file,'old\n');
    let now=100000;
    const watcher=new TradeLogWatcher(file,{clock:()=>now});const result=[];
    watcher.on('trade',x=>result.push(x));watcher.poll();
    fs.appendFileSync(file, line('Buyer') + line('Buyer'));
    watcher.poll();assert.equal(result.length,1);
    assert.equal(result[0].item,'Mesa Prime Blueprint');assert.equal(result[0].price,20);
    now+=12001;fs.appendFileSync(file,line('Buyer'));watcher.poll();assert.equal(result.length,2);
    assert.equal(watcher.status().incoming,2);
  }finally{fs.rmSync(dir,{force:true,recursive:true});}
});
test('missing EE.log produces visible diagnostic state',()=>{
  const watcher=new TradeLogWatcher(path.join(os.tmpdir(),'does-not-exist-tt-192093','EE.log'));
  watcher.poll();assert.match(watcher.status().state,/не найден/);
});

test('quoted sender, tab, public channel and malformed name never become a card',()=>{
  for(const prefix of ['IRC in: Region: @From Buyer:', 'ChatRedux::AddTab: @From Buyer:',
                       '@From Buyer Smith:', 'IRC in: General:', '@From Alex: @From Buyer:']){
    assert.equal(incoming(prefix+' Hello (warframe.market)'),null);
  }
  assert.equal(incoming('@From Alex: (warframe.market) want to buy: Mod for 10 platinum').item,null);
});
