import test from 'node:test';
import assert from 'node:assert/strict';
import {controller} from '../../electron_ui/src/features/goals/controller.mjs';

test('legacy goal slots accept amounts, live balances and resource counts without changing the order ledger',async()=>{
  const saved=new Map();
  const storage={getItem:k=>saved.get(k)??null,setItem:(k,v)=>saved.set(k,v)};
  const id='/Lotus/Ore';
  const read=async(cmd,args)=>{
    assert.equal(cmd,'goal_snapshot');
    if(args.targetId) assert.equal(args.targetId,id);
    return {finance:{revenue:60,expenses:3,paused:false},balances:{credits:0},verified:true,
      items:[{id,name:'Руда',targetable:true,free:2,price:8}],sales:[],warnings:[]};
  };
  const load=controller(storage,read);
  const model=await load({amount:55,targetId:id,quantity:6});
  const [income,collect]=model.goals;
  assert.equal(income.done,57);
  assert.equal(income.total,55);
  assert.equal(collect.done,2);
  assert.equal(collect.total,6);
  assert.match(collect.actions[0].detail,/4 шт. × 8/);
  const reloaded=await controller(storage,read)();
  assert.equal(reloaded.targetId,id);
  assert.equal(reloaded.quantity,6);
  assert.equal((await load({currency:'credits'})).goals[0].done,0);
  assert.equal((await load({currency:'endo'})).goals[0].done,null);
  await assert.rejects(load({quantity:0}));
  await assert.rejects(load({amount:1.5}));
});
