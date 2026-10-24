'use strict';
/** One sound per trade banner, played in its own trusted local renderer. */
const path=require('node:path');
const {pathToFileURL}=require('node:url');

function tradeSoundPath(nativeDir,packaged){
  return path.join(nativeDir,'..',packaged?'dist':'public','audio','trade_notification.wav');
}
function tradeSoundScript(fileUrl){
  // JSON quoting prevents file paths from becoming executable JavaScript.
  return `(async()=>{const audio=document.getElementById('trade-notification-audio');
    if(!audio)throw new Error('trade_audio_element_missing');
    audio.src=${JSON.stringify(fileUrl)};
    audio.currentTime=0;
    await audio.play();
    return 'started';})()`;
}
function playTradeAudio(contents,fileUrl){
  // A simulated user gesture is scoped to this trusted file:// overlay.
  // Do not disable the Chromium autoplay policy for the entire app.
  return contents.executeJavaScript(tradeSoundScript(fileUrl),true);
}
function tradeSoundUrl(nativeDir,packaged){
  return pathToFileURL(tradeSoundPath(nativeDir,packaged)).href;
}
module.exports={tradeSoundPath,tradeSoundUrl,tradeSoundScript,playTradeAudio};
