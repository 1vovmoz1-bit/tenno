'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {SIGNIN_URL,WFM_PARTITION,isTrustedLoginUrl,isWfmCookie,findWfmJwt,
  readWfmCookies,WfmAuthSession}=require('./wfm-auth.cjs');

test('WFM sign-in stays on trusted first-party or Steam HTTPS hosts',()=>{
  assert.equal(SIGNIN_URL,'https://warframe.market/auth/signin');
  assert.equal(isTrustedLoginUrl(SIGNIN_URL),true);
  assert.equal(isTrustedLoginUrl('https://steamcommunity.com/openid/login'),true);
  assert.equal(isTrustedLoginUrl('https://accounts.evil.example/login'),false);
  assert.equal(isTrustedLoginUrl('http://warframe.market/auth/signin'),false);
  assert.equal(isTrustedLoginUrl('https://warframe.market.evil.example'),false);
});

test('only WFM cookies are eligible and expired cookies do not qualify',()=>{
  assert.equal(isWfmCookie({name:'JWT',domain:'.warframe.market',value:'example.jwt'}),true);
  assert.equal(isWfmCookie({name:'JWT',domain:'www.warframe.market',value:'example.jwt'}),true);
  assert.equal(isWfmCookie({name:'JWT',domain:'.evil.example',value:'example.jwt'}),false);
  assert.equal(isWfmCookie({name:'JWT',domain:'.warframe.market',value:'old',expirationDate:1}),false);
  assert.equal(findWfmJwt([{name:'JWT',domain:'.evil.example',value:'evil'},
    {name:'JWT',domain:'.warframe.market',value:'good'}]),'good');
  assert.equal(findWfmJwt([{name:'JWT',domain:'.warframe.market',value:'unsafe token'}]),null);
});

test('login partition persists a browser session across portable EXE upgrades',()=>{
  assert.equal(WFM_PARTITION,'persist:tenno-wfm-login');
});

test('WFM cookies come from verified host URLs only',async()=>{
  const urls=[];
  const values=await readWfmCookies({get:async params=>{
    urls.push(params.url);
    return params.url.includes('www.')?[{name:'JWT',domain:'www.warframe.market',value:'signed'}]:[];
  }});
  assert.deepEqual(urls,['https://warframe.market','https://www.warframe.market']);
  assert.equal(findWfmJwt(values),'signed');
});

test('anonymous JWT 401 is silent and never loops; new login cookie is verified',async()=>{
  let cookie='anonymous',attempts=0;
  const manager=new WfmAuthSession({
    readCookies:async()=>[{name:'JWT',domain:'.warframe.market',value:cookie}],
    verify:async token=>{attempts++;if(token==='anonymous')throw new Error('HTTP 401: unauthorized');return {connected:true,username:'Trader'};}
  });
  assert.equal((await manager.connect()).kind,'waiting');
  assert.equal((await manager.connect()).kind,'waiting');
  assert.equal(attempts,1);
  cookie='real-jwt-cookie';
  const restored=await manager.connect();
  assert.equal(restored.kind,'connected');
  assert.equal(restored.state.username,'Trader');
  assert.equal(attempts,2);
  assert.equal((await manager.connect()).kind,'connected');
  assert.equal(attempts,2);
});

test('saved session reconnects on next launch, explicit logout resets state',async()=>{
  let cookie='valid-cookie',calls=0;
  const opts={readCookies:async()=>cookie?[{name:'JWT',domain:'.warframe.market',value:cookie}]:[],
    verify:async()=>{calls++;return {connected:true,username:'Tester'};}};
  const first=new WfmAuthSession(opts);
  assert.equal((await first.connect()).kind,'connected');
  await first.invalidate();
  cookie='';
  assert.equal((await first.connect()).kind,'missing');
  cookie='valid-cookie';
  const next=new WfmAuthSession(opts);
  assert.equal((await next.connect()).kind,'connected');
  assert.equal(calls,2);
});

test('no raw cookie leaks in auth state or unexpected network errors',async()=>{
  const secret='private-token-value-123';
  const state=new WfmAuthSession({
    readCookies:async()=>[{name:'JWT',domain:'.warframe.market',value:secret}],
    verify:async()=>{throw new Error('Network Error '+secret);}
  });
  const result=await state.connect();
  assert.deepEqual(result,{kind:'error',reason:'network'});
  assert.equal(JSON.stringify(state).includes(secret),false);
});

test('new signed-in cookie is not lost while anonymous request is still pending',async()=>{
  let cookie='anonymous', calls=0, release;
  const gate=new Promise(resolve=>release=resolve);
  const auth=new WfmAuthSession({
    readCookies:async()=>[{name:'JWT',domain:'.warframe.market',value:cookie}],
    verify:async token=>{
      calls++;
      if(token==='anonymous'){await gate;throw new Error('HTTP 401');}
      return {connected:true,username:'Buyer'};
    }
  });
  const anon=auth.connect();
  cookie='signed-in';
  const fresh=auth.connect();
  release();
  assert.equal((await anon).kind,'waiting');
  assert.equal((await fresh).kind,'connected');
  assert.equal(calls,2);
});


test('stale anonymous cookie cannot mask valid cookie on another WFM host',async()=>{
  let attempts=0;
  const auth=new WfmAuthSession({
    readCookies:async()=>[
      {name:'JWT',domain:'warframe.market',value:'anonymous'},
      {name:'JWT',domain:'www.warframe.market',value:'valid'}
    ],
    verify:async token=>{
      attempts++;
      if(token==='anonymous')throw new Error('HTTP 401');
      return {connected:true,username:'RealPlayer'};
    }
  });
  const status=await auth.connect();
  assert.equal(status.kind,'connected');
  assert.equal(status.state.username,'RealPlayer');
  assert.equal(attempts,2);
});
