'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const {PythonEngine}=require('./backend.cjs');

test('Python desktop bridge: safe request/response and no secret in public state',async()=>{
  const e=new PythonEngine({root:path.resolve(__dirname,'..','..'),python:process.env.TENNO_PYTHON||'python3'});
  e.start();
  try{
    const state=await e.request('status',{},15000);
    assert.equal(typeof state.connected,'boolean');
    assert.equal('token' in state,false);
    const listing=await e.request('inventory',{},15000);
    assert.ok(Array.isArray(listing.items));
    await assert.rejects(()=>e.request('run arbitrary code',{},6000),/Неизвестная команда/);
    await assert.rejects(()=>e.request('market_preview',{action:'delete',id:'bogus'},6000),/Нет подтверждённой API-сессии/);
    await assert.rejects(()=>e.request('market_confirm',{ticket:'bogus',confirmed:true},6000),/подтверди действие/);
    for(const cmd of ['order_delete','order_close','order_update','publish'])
      await assert.rejects(()=>e.request(cmd,{id:'bogus'},6000),/Неизвестная команда/);
  }finally{e.stop();}
});
