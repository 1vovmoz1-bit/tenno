'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const vm=require('node:vm');
const fs=require('node:fs');
const {tradeSoundPath,tradeSoundUrl,tradeSoundScript,playTradeAudio}=require('./trade-notification.cjs');

test('audio exists in the development tree and packaging path uses dist',()=>{
  const nativeDir=__dirname;
  const development=tradeSoundPath(nativeDir,false);
  const packaged=tradeSoundPath(nativeDir,true);
  assert.equal(development,path.join(nativeDir,'..','public','audio','trade_notification.wav'));
  assert.equal(packaged,path.join(nativeDir,'..','dist','audio','trade_notification.wav'));
  assert.equal(fs.existsSync(development),true);
  assert.match(tradeSoundUrl(nativeDir,false),/^file:\/\//);
});

test('trusted playback simulates the user gesture exactly once',async()=>{
  const calls=[];
  const audio={src:'',currentTime:12,play:()=>{calls.push('play');return Promise.resolve();}};
  const source=tradeSoundScript('file:///C:/Tenno%20Trade/trade_notification.wav');
  await vm.runInNewContext(source,{document:{getElementById:id=>id==='trade-notification-audio'?audio:null}});
  assert.equal(audio.src,'file:///C:/Tenno%20Trade/trade_notification.wav');
  assert.equal(audio.currentTime,0);
  assert.deepEqual(calls,['play']);
  const contents={executeJavaScript:(script,gesture)=>{calls.push(gesture);return Promise.resolve('started');}};
  assert.equal(await playTradeAudio(contents,'file:///audio.wav'),'started');
  assert.deepEqual(calls,['play',true]);
});

test('audio failures propagate and filenames cannot inject JavaScript',async()=>{
  const audio={src:'',currentTime:1,play:()=>Promise.reject(new Error('NotAllowedError'))};
  const dangerous='file:///a.wav\';globalThis.injected=true;//';
  await assert.rejects(
    vm.runInNewContext(tradeSoundScript(dangerous),
      {document:{getElementById:()=>audio}}),
    /NotAllowedError/
  );
  assert.equal(audio.src,dangerous);
  await assert.rejects(vm.runInNewContext(tradeSoundScript('file:///x.wav'),
    {document:{getElementById:()=>null}}),/trade_audio_element_missing/);
});

test('one banner audio source; no second native or Svelte audio path',()=>{
  const main=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
  const ui=fs.readFileSync(path.join(__dirname,'..','src','App.svelte'),'utf8');
  const overlay=fs.readFileSync(path.join(__dirname,'overlay.html'),'utf8');
  assert.match(main,/playTradeAudio\(win\.webContents,/);
  assert.doesNotMatch(main,/new Notification\(/);
  assert.doesNotMatch(ui,/tradeAudio\.play\(/);
  assert.match(overlay,/id="trade-notification-audio"/);
});
