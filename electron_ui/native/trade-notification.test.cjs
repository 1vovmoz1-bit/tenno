'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const {EventEmitter}=require('node:events');
const {tradeSoundPath,soundCommand,playTradeAudio}=require('./trade-notification.cjs');

test('original WAV exists in public and is packaged under dist',()=>{
  const dev=tradeSoundPath(__dirname,false);
  const packaged=tradeSoundPath(__dirname,true);
  assert.equal(dev,path.join(__dirname,'..','public','audio','trade_notification.wav'));
  assert.equal(packaged,path.join(__dirname,'..','dist','audio','trade_notification.wav'));
  assert.ok(fs.existsSync(dev));
  assert.ok(fs.statSync(dev).size>1000);
});

test('native SoundPlayer receives an encoded literal path without injection',async()=>{
  const unsafe="C:\\Users\\A'; throw 'injection'\\notice.wav";
  const command=Buffer.from(soundCommand(unsafe),'base64').toString('utf16le');
  assert.match(command,/System\.Media\.SoundPlayer/);
  assert.match(command,/PlaySync\(\)/);
  assert.doesNotMatch(command,/throw 'injection'/);
  const calls=[];
  const spy=(binary,args,options)=>{
    const child=new EventEmitter();
    calls.push({binary,args,options});
    queueMicrotask(()=>child.emit('close',0));
    return child;
  };
  assert.equal(await playTradeAudio(unsafe,{spawnProcess:spy,platform:'win32',fileExists:()=>true}),'completed');
  assert.equal(calls.length,1);
  assert.equal(calls[0].binary,'powershell.exe');
  assert.equal(calls[0].args.filter(x=>x==='-EncodedCommand').length,1);
  assert.equal(calls[0].options.windowsHide,true);
});

test('native player failures surface without pretending audio succeeded',async()=>{
  await assert.rejects(playTradeAudio('missing.wav',{platform:'win32',fileExists:()=>false}),/sound_file_missing/);
  await assert.rejects(playTradeAudio('existing.wav',{platform:'linux',fileExists:()=>true}),/sound_windows_only/);
  const bad=()=>{const child=new EventEmitter();queueMicrotask(()=>child.emit('close',1));return child;};
  await assert.rejects(playTradeAudio('existing.wav',{platform:'win32',fileExists:()=>true,spawnProcess:bad}),/native_sound_exit_1/);
  const broken=()=>{const child=new EventEmitter();queueMicrotask(()=>child.emit('error',new Error('launch_error')));return child;};
  await assert.rejects(playTradeAudio('existing.wav',{platform:'win32',fileExists:()=>true,spawnProcess:broken}),/launch_error/);
});

test('one native WAV owner; no browser autoplay or duplicate notification',()=>{
  const main=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
  const html=fs.readFileSync(path.join(__dirname,'overlay.html'),'utf8');
  const ui=fs.readFileSync(path.join(__dirname,'..','src','App.svelte'),'utf8');
  assert.match(main,/void playTradeAudio\(audioPath\)/);
  assert.match(main,/tradeSoundActive=true/);
  assert.match(main,/tradeSoundActive=false/);
  assert.doesNotMatch(main,/new Notification\(/);
  assert.doesNotMatch(html,/<audio\b|\.play\(/);
  assert.doesNotMatch(ui,/tradeAudio\.play\(/);
  assert.match(html,/id="sender"/);
  assert.match(html,/id="platinum"/);
  assert.ok(html.includes('platinum.png'));
});
