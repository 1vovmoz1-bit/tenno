'use strict';
/** A single Windows-native WAV playback per trade notice.
 *  Renderer autoplay can resolve Audio.play() yet remain inaudible if the
 *  window is backgrounded or Chromium uses a blocked audio endpoint.
 *  The OS SoundPlayer uses the selected Windows output and does not require
 *  focus, Chromium permissions, or a second playback fallback.
 */
const path=require('node:path');
const fs=require('node:fs');
const {spawn}=require('node:child_process');

function tradeSoundPath(nativeDir,packaged){
  return path.join(nativeDir,'..',packaged?'dist':'public','audio','trade_notification.wav');
}
// Keep the signed PCM samples and the OS mixer separate. Work on a private
// buffer so the original WAV and the user's Windows volume never change.
function scaleWave(bytes,volume){
  const invalid=()=>{throw new Error('Нужен WAV PCM, 1–2 канала, до 15 секунд и 8 МБ.');};
  if(bytes.length<44||bytes.toString('latin1',0,4)!=='RIFF'||bytes.toString('latin1',8,12)!=='WAVE'
      ||bytes.readUInt32LE(4)!==bytes.length-8)invalid();
  let step,rate,align,start,end;
  for(let i=12;i+8<=bytes.length;){
    const tag=bytes.toString('latin1',i,i+4),size=bytes.readUInt32LE(i+4);
    i+=8;
    if(i+size>bytes.length)invalid();
    if(tag==='fmt '){
      if(step||size<16||bytes.readUInt16LE(i)!==1)invalid();
      const channels=bytes.readUInt16LE(i+2);
      rate=bytes.readUInt32LE(i+4);
      align=bytes.readUInt16LE(i+12);
      step=bytes.readUInt16LE(i+14)/8;
      if(![1,2].includes(channels)||![1,2,3,4].includes(step)||align!==channels*step||
          !rate||rate>192000||bytes.readUInt32LE(i+8)!==rate*align)invalid();
    }else if(tag==='data'){
      if(!step||start||!size||size%align||size>rate*align*15)invalid();
      start=i;end=i+size;
    }
    i+=size+(size%2);
  }
  if(!start)invalid();
  if(volume!==100){
    const gain=volume/100;
    for(let i=start;i<end;i+=step){
      if(step===1)bytes[i]=128+Math.round((bytes[i]-128)*gain);
      else bytes.writeIntLE(Math.round(bytes.readIntLE(i,step)*gain),i,step);
    }
  }
  return bytes;
}
async function readWave(filePath,volume=100){
  const file=await fs.promises.open(filePath,'r');
  try{
    const stat=await file.stat();
    if(!stat.isFile())throw new Error('Выбери файл WAV.');
    const {size}=stat;
    if(size>8*1024*1024)throw new Error('Файл WAV больше 8 МБ.');
    const bytes=Buffer.alloc(size);
    const {bytesRead}=await file.read(bytes,0,size,0);
    return scaleWave(bytes.subarray(0,bytesRead),volume);
  }finally{await file.close();}
}
function soundCommand(filePath){
  // Path is base64-encoded as literal UTF-8, never interpolated as PS source.
  const source=filePath?[
    "$p=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+Buffer.from(filePath,'utf8').toString('base64')+"'))",
    '$s=New-Object System.Media.SoundPlayer($p)'
  ]:[
    '$m=New-Object System.IO.MemoryStream',
    '[Console]::OpenStandardInput().CopyTo($m)',
    '$m.Position=0',
    '$s=New-Object System.Media.SoundPlayer',
    '$s.Stream=$m'
  ];
  const script=[
    "$ErrorActionPreference='Stop'",
    ...source,
    '$s.Load()',
    '$s.PlaySync()'
  ].join(';');
  return Buffer.from(script,'utf16le').toString('base64');
}
async function playTradeAudio(filePath,{volume=100,custom=false,spawnProcess=spawn,platform=process.platform,fileExists=fs.existsSync}={}){
  if(!Number.isInteger(volume)||volume<0||volume>100)throw new Error('invalid_volume');
  if(!volume)return 'muted';
  if(platform!=='win32')throw new Error('sound_windows_only');
  if(!fileExists(filePath))throw new Error('sound_file_missing');
  const pcm=volume===100&&!custom?null:await readWave(filePath,volume);
  return new Promise((resolve,reject)=>{
    let child;
    try{
      child=spawnProcess('powershell.exe',[
        '-NoLogo','-NoProfile','-NonInteractive','-WindowStyle','Hidden',
        '-EncodedCommand',soundCommand(pcm?null:filePath)
      ],{windowsHide:true,stdio:pcm?['pipe','ignore','ignore']:'ignore',timeout:22000});
    }catch(err){reject(err);return;}
    let done=false;
    const finish=(err)=>{
      if(done)return;
      done=true;
      if(err)reject(err);else resolve('completed');
    };
    child.once('error',finish);
    child.once('close',code=>finish(code===0?null:new Error('native_sound_exit_'+code)));
    if(pcm){
      child.stdin.once('error',finish);
      child.stdin.end(pcm);
    }
  });
}
module.exports={tradeSoundPath,soundCommand,playTradeAudio,readWave};
