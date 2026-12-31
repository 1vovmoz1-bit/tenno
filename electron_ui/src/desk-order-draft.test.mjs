import test from 'node:test';
import assert from 'node:assert/strict';
import {priceCue,previewArgs,exactOrder,plainError} from './desk-order-draft.mjs';
const item={item_id:'mod',max_rank:10,max_charges:3,stale:false};
const now=10_000,variant={rank:0,charges:3};
const buy=(p,more={})=>({...variant,status:'ingame',quantity:6,per_trade:1,platinum:p,...more});
const book={item,checked:9,ttl:3,stale:false,buyers:[buy(9),buy(11),buy(90,{rank:10}),buy(88,{status:'offline'}),buy(99,{per_trade:2})],sellers:[buy(20),buy(15)]};
test('quotes compare the selected side, exact rank/charges, status and lot',()=>{
  assert.equal(priceCue(book,variant,'buy',1,now),11);assert.equal(priceCue(book,variant,'sell',1,now),15);
  assert.equal(priceCue(book,variant,'buy',2,now),99);assert.equal(priceCue(book,{rank:0},'buy',1,now),null);
});
test('unknown, stale, future and malformed offers never become suggested prices',()=>{
  for(const b of [{...book,stale:true},{...book,checked:15},{...book,item:{...item,stale:true}},{...book,checked:1}])assert.equal(priceCue(b,variant,'sell',1,now),null);
  const variants=[buy(0),buy(900001),buy(5,{per_trade:3}),buy(4,{quantity:0}),buy(3,{charges:null})];
  assert.equal(priceCue({...book,buyers:variants},variant,'buy',1,now),null);
});
test('canonical create sends no private desk fields, unsupported variants or bulk defaults',()=>{
  const args=previewArgs(item,{...variant,subtype:'x',unexpected:1},'sell',23,2,1);
  assert.deepEqual(args,{action:'create',item_id:'mod',type:'sell',platinum:23,quantity:2,visible:true,rank:0,charges:3});
  assert.equal(previewArgs({...item,bulk:true},variant,'buy',99,6,3).per_trade,3);
});
test('opening a reconciled order requires one exact ID with exact terms including stars and visibility',()=>{
  const args={action:'create',type:'sell',item_id:'mod',platinum:8,quantity:3,per_trade:3,visible:true,amber_stars:0,cyan_stars:3};
  const match={id:'right',itemId:'mod',type:'sell',platinum:8,quantity:3,perTrade:3,visible:true,amberStars:0,cyanStars:3};
  assert.equal(exactOrder([{...match,id:'wrong',amberStars:null},match,{...match,id:'hidden',visible:false}],args),'right');
  assert.equal(exactOrder([match,{...match,id:'also'}],args),'');assert.equal(exactOrder([{...match,perTrade:null}],args),'');
});
test('authorization and rate limits offer a non-technical next step',()=>{
  assert.match(plainError(Error('429 Too Many Requests')),/Подожди/);assert.match(plainError(Error('401 Unauthorized')),/Войди/);
});
