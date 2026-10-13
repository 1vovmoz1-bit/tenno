'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {SIGNIN_URL,HOME_URL,loadMarketLoginPage}=require('./login-entry.cjs');

test('opens WFM sign-in directly when deep link works',async()=>{
  const urls=[];
  const result=await loadMarketLoginPage({loadURL:async url=>{urls.push(url);}});
  assert.deepEqual(urls,[SIGNIN_URL]);
  assert.deepEqual(result,{loaded:true,kind:'signin'});
});

test('WFM sign-in ERR_FAILED falls back to same-site homepage without closing browser',async()=>{
  const urls=[];
  const result=await loadMarketLoginPage({loadURL:async url=>{
    urls.push(url);
    if(url===SIGNIN_URL)throw new Error('ERR_FAILED (-2)');
  }});
  assert.deepEqual(urls,[SIGNIN_URL,HOME_URL]);
  assert.deepEqual(result,{loaded:true,kind:'home-fallback'});
});

test('both routes failing returns sanitized network state, not raw URLs or tokens',async()=>{
  const result=await loadMarketLoginPage({loadURL:async()=>{throw Object.assign(new Error('sensitive-data'),{errno:-2});}});
  assert.deepEqual(result,{loaded:false,kind:'network-error',code:-2});
  assert.equal(JSON.stringify(result).includes('sensitive-data'),false);
});

test('closing the browser mid-login is benign',async()=>{
  const contents={isDestroyed:()=>true,loadURL:async()=>{throw Error('ERR_ABORTED');}};
  const result=await loadMarketLoginPage(contents);
  assert.deepEqual(result,{loaded:false,kind:'closed'});
});
