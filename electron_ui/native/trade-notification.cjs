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
function soundCommand(filePath){
  // Path is base64-encoded as literal UTF-8, never interpolated as PS source.
  const pathBase64=Buffer.from(filePath,'utf8').toString('base64');
  const script=[
    "$ErrorActionPreference='Stop'",
    "$p=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+pathBase64+"'))",
    '$s=New-Object System.Media.SoundPlayer($p)',
    '$s.Load()',
    '$s.PlaySync()'
  ].join(';');
  return Buffer.from(script,'utf16le').toString('base64');
}
function playTradeAudio(filePath,{spawnProcess=spawn,platform=process.platform,fileExists=fs.existsSync}={}){
  return new Promise((resolve,reject)=>{
    if(platform!=='win32')return reject(new Error('sound_windows_only'));
    if(!fileExists(filePath))return reject(new Error('sound_file_missing'));
    let child;
    try{
      child=spawnProcess('powershell.exe',[
        '-NoLogo','-NoProfile','-NonInteractive','-WindowStyle','Hidden',
        '-EncodedCommand',soundCommand(filePath)
      ],{windowsHide:true,stdio:'ignore'});
    }catch(err){reject(err);return;}
    let done=false;
    const finish=(err)=>{
      if(done)return;
      done=true;
      if(err)reject(err);else resolve('completed');
    };
    child.once('error',finish);
    child.once('close',code=>finish(code===0?null:new Error('native_sound_exit_'+code)));
  });
}
module.exports={tradeSoundPath,soundCommand,playTradeAudio};
