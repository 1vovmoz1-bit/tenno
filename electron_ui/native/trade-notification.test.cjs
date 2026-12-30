'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const {EventEmitter}=require('node:events');
const {Writable}=require('node:stream');
const vm=require('node:vm');
const os=require('node:os');
const {createTradeAudio,createTradeDelivery,chooseTradeWave}=require('./trade-audio.cjs');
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
  assert.match(main,/await playTradeAudio\(audioPath,\{volume,custom\}\)/);
  assert.equal(main.match(/playTradeAudio\(/g).length,1);
  assert.match(main,/ipcMain\.handle\('desk-audio',[^]*?if\(!desk\.owns\(event\.sender\)\)throw/);
  assert.match(main,/if\(delivery\.banner&&!desk\.win\)overlayMessage/);
  assert.match(ui,/if\(x\.banner!==false\)notice/);
  assert.match(main,/tradeSoundActive=true/);
  assert.match(main,/tradeSoundActive=false/);
  assert.doesNotMatch(main,/new Notification\(/);
  assert.doesNotMatch(html,/<audio\b|\.play\(/);
  assert.doesNotMatch(ui,/tradeAudio\.play\(/);
  assert.match(html,/id="sender"/);
  assert.match(html,/id="platinum"/);
  assert.ok(html.includes('wukong'));
});

test('four notification modes deduplicate a request ID, never a repeated sender',()=>{
  const send=createTradeDelivery();
  assert.deepEqual(send('a','both'),{banner:true,sound:true});
  assert.equal(send('a','sound'),null);
  assert.deepEqual(send('b','sound'),{banner:false,sound:true});
  assert.deepEqual(send('c','banner'),{banner:true,sound:false});
  assert.deepEqual(send('d','off'),{banner:false,sound:false});
  assert.equal(send('d','both'),null);
  assert.deepEqual(send('d','off',true),{banner:true,sound:true});
  assert.ok(send(null,'both'));
  assert.ok(send(null,'both'));
});

function fixture(t){
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'tenno-audio-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  return dir;
}

test('preferences persist, preview does not save, IPC cannot supply a custom path',async t=>{
  const dir=fixture(t),previews=[];
  const deps={preview:s=>previews.push(s),choose:async()=>null};
  const {handle}=createTradeAudio(dir,deps);
  const defaults={mode:'both',volume:100,custom:false,filename:''};
  assert.deepEqual(await handle({action:'get'}),defaults);
  assert.deepEqual(await handle({action:'choose',file:'/tmp/secret.wav'}),defaults);
  await assert.rejects(handle({action:'preview',volume:0}),/0 %/);
  await handle({action:'preview',volume:12,mode:'off'});
  assert.deepEqual(previews,[{...defaults,volume:12,mode:'off'}]);
  assert.deepEqual(await handle({action:'get'}),defaults);
  for(const invalid of [{mode:'bad'},{custom:true,filename:'bad.wav'},{custom:1},
    {volume:-1},{volume:101},{volume:'8'},{volume:Infinity},{action:'run'}]){
    await assert.rejects(handle({action:'save',...invalid}));
  }
  await handle({action:'save',volume:0,mode:'banner',filename:'bad.wav'});
  assert.deepEqual(createTradeAudio(dir,deps).get(),{...defaults,mode:'banner',volume:0});
  fs.writeFileSync(path.join(dir,'trade-audio.json'),'{bad');
  assert.deepEqual(createTradeAudio(dir,deps).get(),defaults);
});

test('native picker stores only a validated local PCM copy and preserves prior sound on failure',async t=>{
  const dir=fixture(t);
  let file=path.join(dir,"Тэнно 'эс'.WAV");
  const source=fs.readFileSync(tradeSoundPath(__dirname,false));
  fs.writeFileSync(file,source);
  let previewPath;
  const deps={choose:async()=>file,preview:(_settings,candidate)=>{previewPath=candidate;}};
  const audio=createTradeAudio(dir,deps);
  const expected={mode:'both',volume:100,custom:true,filename:path.basename(file)};
  assert.deepEqual(await audio.handle({action:'choose'}),expected);
  assert.equal(audio.get().custom,false);
  await audio.handle({action:'preview',custom:true});
  assert.equal(previewPath,file);
  // Reopening preferences without Save discards the selection.
  assert.equal((await audio.handle({action:'get'})).filename,'');
  await assert.rejects(audio.handle({action:'save',custom:true}));
  await audio.handle({action:'choose'});
  fs.writeFileSync(file,Buffer.from('bad'));
  await assert.rejects(audio.handle({action:'save',custom:true}),/WAV PCM/);
  assert.equal(audio.get().custom,false);
  fs.writeFileSync(file,source);
  assert.deepEqual(await audio.handle({action:'save',custom:true}),expected);
  fs.rmSync(file);
  assert.deepEqual(fs.readFileSync(audio.file()),source);
  file=path.join(dir,'bad.wav');
  fs.writeFileSync(file,Buffer.from('RIFF'));
  await assert.rejects(audio.handle({action:'choose'}),/WAV PCM/);
  fs.writeFileSync(file,source);
  fs.truncateSync(file,8*1024*1024+1);
  await assert.rejects(audio.handle({action:'choose'}),/8 МБ/);
  file='//example/share/bad.wav';
  await assert.rejects(audio.handle({action:'choose'}),/локальный/);
  assert.deepEqual(createTradeAudio(dir,deps).get(),expected);
  assert.deepEqual(await audio.handle({action:'save',custom:false}),{...expected,custom:false});
  assert.deepEqual(await audio.handle({action:'save',custom:true}),expected);
});

test('half volume scales signed PCM data only, keeps original WAV and does not access the system mixer',async()=>{
  const file=tradeSoundPath(__dirname,false);
  const source=fs.readFileSync(file);
  let wave;
  const spawnProcess=(_binary,args,options)=>{
    const child=new EventEmitter();
    assert.equal(options.stdio[0],'pipe');
    const script=Buffer.from(args.at(-1),'base64').toString('utf16le');
    assert.match(script,/OpenStandardInput/);
    assert.match(script,/System\.Media\.SoundPlayer/);
    child.stdin=new Writable({write(buffer,_encoding,done){
      wave=buffer;
      done();
      queueMicrotask(()=>child.emit('close',0));
    }});
    return child;
  };
  await playTradeAudio(file,{platform:'win32',spawnProcess,volume:50});
  const data=source.indexOf('data')+8;
  assert.ok(data>8);
  assert.deepEqual(wave.subarray(0,data),source.subarray(0,data));
  assert.notDeepEqual(wave,source);
  for(let i=data;i<source.length;i+=2)assert.equal(wave.readInt16LE(i),Math.round(source.readInt16LE(i)/2)||0);
  assert.deepEqual(fs.readFileSync(file),source);
  assert.equal(await playTradeAudio(file,{platform:'win32',spawnProcess:assert.fail,volume:0}),'muted');
});

test('native WAV dialog skips only its own blur, then desk closes normally',async()=>{
  const {GuideWindow}=require('./guide-window.cjs');
  class Window extends EventEmitter{
    webContents=Object.assign(new EventEmitter(),{setWindowOpenHandler(){}});
    setAlwaysOnTop(){} setBounds(){} show(){} focus(){} close(){}
    isDestroyed(){return false;}
    isFocused(){return true;}
  }
  const desk=new GuideWindow({BrowserWindow:Window,foreground:async()=>({}),toDip:x=>x,boundsFor:x=>x,
    load:async()=>{},onError:assert.fail});
  await desk.toggle();
  const win=desk.win;
  const result=await chooseTradeWave(desk,{showOpenDialog:async parent=>{
    assert.equal(parent,win);
    parent.emit('blur');
    assert.equal(desk.win,win);
    return {canceled:true};
  }});
  assert.equal(result,null);
  assert.equal(desk.win,win);
  win.emit('blur');
  assert.equal(desk.win,null);
});

test('banner preserves explicit variant, quantity, unit price and missing fields',()=>{
  const html=fs.readFileSync(path.join(__dirname,'overlay.html'),'utf8');
  const elements=Object.fromEntries([...html.matchAll(/id="(\w+)"/g)].map(([,id])=>[id,{}]));
  let render;
  vm.runInNewContext(html.match(/<script>([^]+?)<\/script>/)[1],{
    window:{tradeOverlay:{onTrade:fn=>{render=fn;}}},document:{getElementById:id=>elements[id]}});
  render({sender:'Игрок',item:'Фэз',rank:0,charges:3,subtype:'Вариант',quantity:2,price:12});
  assert.equal(elements.sender.textContent,'Игрок');
  assert.equal(elements.item.textContent,'Фэз');
  assert.equal(elements.variant.textContent,'Ранг 0 · Заряды 3 · Вариант');
  assert.equal(elements.quantity.textContent,'2 шт.');
  assert.equal(elements.amount.textContent,'12');
  assert.equal(elements.unit.hidden,false);
  render({sender:'Игрок',price:null});
  for(const id of ['quantity','variant','price','unit'])assert.equal(elements[id].hidden,true);
});
