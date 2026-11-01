'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {incoming,TradeLogWatcher}=require('./log-watcher.cjs');
test('Russian WFM message from screenshot parses sender, item and platinum',()=>{
 const value=incoming('1250 Chat [Info]: @From Newicrem : Привет! Я хочу купить: Фэз (ранг 0) за 7 платины. (warframe.market)');
 assert.equal(value.sender,'Newicrem');assert.equal(value.item,'Фэз (ранг 0)');assert.equal(value.price,7);
 assert.equal(incoming('123 IRC out: @To Newicrem : (warframe.market)'),null);
});
test('alternate IRC in format and fragmented UTF-8 messages are handled once',()=>{
 const value=incoming('IRC in: Newicrem: Hi! I want to buy: Fass for 8 platinum (warframe.market)');
 assert.equal(value?.sender,'Newicrem');assert.equal(value?.price,8);
 const watcher=new TradeLogWatcher('unused');
 let calls=0;watcher.on('trade',()=>calls++);
 watcher._feed('124 Chat [Info]: @From Newicrem : Привет! Я хочу купить: Фэз за 7 платины. (warframe.market)\n');
 assert.equal(calls,1);
 watcher._feed('124 Chat [Info]: @From Newicrem : Привет! Я хочу купить: Фэз за 7 платины. (warframe.market)\n');
 assert.equal(calls,1);
});
