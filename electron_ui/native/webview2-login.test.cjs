'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {EventEmitter}=require('node:events');
const {nativeHostPath,isCandidate,runNativeHost}=require('./webview2-login.cjs');
const fs=require('node:fs');
const path=require('node:path');

function fakeChild(lines,{exit=false}={}){
  const child=new EventEmitter();
  const out=new EventEmitter();
  out.setEncoding=()=>{};
  child.stdout=out;
  child.stdin={write(message){child.commands.push(message)}};
  child.commands=[];
  child.exitCode=null;
  child.kill=()=>{child.exitCode=1;};
  process.nextTick(()=>{
    for(const line of lines)out.emit('data',line+'\n');
    if(exit){child.exitCode=0;child.emit('exit',0);}
  });
  return child;
}

test('native helper resolves to prior app-owned WebView2 host for source and portable',()=>{
  const root=path.join('C:','work','tenno');
  assert.equal(nativeHostPath({root}),path.join(root,'native_webview2','build','WFMLogin.exe'));
  assert.equal(nativeHostPath({packaged:true,resourcesPath:path.join('C:','app','resources')}),
    path.join('C:','app','resources','wfm_native','WFMLogin.exe'));
});

test('valid host candidates exclude whitespace or large tokens',()=>{
  assert.equal(isCandidate('abc.def.ghi'),true);
  assert.equal(isCandidate('test token'),false);
  assert.equal(isCandidate('a'.repeat(8193)),false);
});

test('silent WebView2 probe verifies an old session with Python before connecting',async()=>{
  const child=fakeChild(['JWT\tlegacy-jwt-token']);
  let checked='', command;
  const result=await runNativeHost({file:'WFMLogin.exe',mode:'probe',timeoutMs:200,
    spawnProcess:(_file,args)=>{assert.deepEqual(args,['--probe']);return child;},
    verify:async token=>{checked=token;return {connected:true,username:'Tenno'};}});
  assert.equal(checked,'legacy-jwt-token');
  assert.equal(result.kind,'connected');
  assert.equal(result.state.username,'Tenno');
  assert.ok(child.commands.includes('OK\n'));
  assert.equal(JSON.stringify(result).includes('legacy-jwt-token'),false);
});

test('anonymous or rejected JWT is never sent as successful connection',async()=>{
  const child=fakeChild(['JWT\tguest-jwt-token','NONE']);
  const result=await runNativeHost({file:'WFMLogin.exe',mode:'probe',timeoutMs:200,
    spawnProcess:()=>child, verify:async()=>{throw new Error('HTTP 401 secret');}});
  assert.notEqual(result.kind,'connected');
  assert.equal(JSON.stringify(result).includes('secret'),false);
});

test('native helper logout clears only its own WFM session',async()=>{
  const child=fakeChild(['CLEARED']);
  const result=await runNativeHost({file:'WFMLogin.exe',mode:'clear',timeoutMs:200,
    spawnProcess:(_file,args)=>{assert.deepEqual(args,['--clear']);return child;}});
  assert.deepEqual(result,{kind:'cleared'});
});

test('helper startup failure never leaks raw process output',async()=>{
  const child=fakeChild(['ERROR\tunsafe from helper: JWT super-secret']);
  const result=await runNativeHost({file:'WFMLogin.exe',mode:'probe',verify:async()=>({connected:false}),
    spawnProcess:()=>child,timeoutMs:200});
  assert.deepEqual(result,{kind:'error',reason:'webview'});
});

test('only native login is interactive and cancellation produces no success',async()=>{
  const child=fakeChild(['CANCEL']);
  const result=await runNativeHost({file:'WFMLogin.exe',mode:'login',verify:async()=>({connected:true}),
    spawnProcess:(_file,args,opts)=>{assert.deepEqual(args,[]);assert.equal(opts.shell,false);return child;},timeoutMs:200});
  assert.equal(result.kind,'cancelled');
});

test('native WebView2 build is optional; Electron WFM login is always retained',()=>{
  const config=fs.readFileSync(path.resolve(__dirname,'..','electron-builder.config.cjs'),'utf8');
  const driver=fs.readFileSync(path.resolve(__dirname,'..','..','tenno_windows_builder.py'),'utf8');
  const main=fs.readFileSync(path.resolve(__dirname,'main.cjs'),'utf8');
  assert.match(config,/needed\.every/);
  assert.match(config,/hasNative \? \[\{from:'\.\.\/native_webview2\/build'/);
  assert.match(driver,/build_native_webview2.py/);
  assert.match(driver,/required=False/);
  assert.match(main,/marketLogin\(true\)/);
  const source=fs.readFileSync(path.resolve(__dirname,'..','..','native_webview2','WFMLogin.cs'),'utf8');
  assert.match(source,/WFM_WebView2_Profile/);
  assert.match(source,/--probe/);
  assert.match(source,/--clear/);
  assert.match(source,/DeleteCookie/);
});
