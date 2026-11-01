'use strict';
const fs=require('node:fs');
const path=require('node:path');
const DEFAULT='Control+Shift+O';
// Only keys with explicit modifiers are allowed so gameplay movement remains untouched.
function validHotkey(value){
  if(typeof value!=='string'||value.length>40)return false;
  const normalized=value.trim();
  return /^(?:(?:Control|Alt|Shift)\+){2,}(?:[A-Z]|F(?:[1-9]|1[0-2]))$/.test(normalized) &&
    normalized.includes('Control+') && normalized.includes('Shift+') &&
    normalized!=='Control+Shift+R';
}
function loadHotkey(dir){
  try{
    const value=JSON.parse(fs.readFileSync(path.join(dir,'world-overlay-hotkey.json'),'utf8')).hotkey;
    return validHotkey(value)?value:DEFAULT;
  }catch{return DEFAULT;}
}
function saveHotkey(dir,value){
  if(!validHotkey(value))throw new Error('invalid_overlay_hotkey');
  fs.mkdirSync(dir,{recursive:true});
  const dest=path.join(dir,'world-overlay-hotkey.json');
  const temp=dest+'.tmp';
  fs.writeFileSync(temp,JSON.stringify({hotkey:value}),'utf8');
  fs.renameSync(temp,dest);
}
function safeWorldOverlay(payload,now=Math.floor(Date.now()/1000)){
  const cycles=(Array.isArray(payload?.cycles)?payload.cycles:[])
    .filter(x=>['earth','cetus','vallis','cambion'].includes(x?.key))
    .map(x=>({key:x.key,name:String(x.name||'').slice(0,50),
      state:String(x.state||'').slice(0,30),
      expiry:Number.isFinite(Number(x.expiry))&&Number(x.expiry)>now?Number(x.expiry):null}));
  const priority={'Реквием':0,'Омния':1};
  const fissures=(Array.isArray(payload?.fissures)?payload.fissures:[])
    .filter(x=>Object.hasOwn(priority,String(x?.tier||x?.name||'')) &&
       Number.isFinite(Number(x?.expiry))&&Number(x.expiry)>now)
    .sort((a,b)=>(priority[a.tier||a.name]-priority[b.tier||b.name])||Number(a.expiry)-Number(b.expiry))
    .slice(0,6).map(x=>({
      tier:String(x.tier||x.name).slice(0,15),mission:String(x.mission||'').slice(0,45),
      node:String(x.node||'').slice(0,68),expiry:Number(x.expiry),
      mode:x.is_hard===true?'Сталь':x.is_hard===false?'Обычная':'—'
    }));
  return {cycles,fissures,now};
}
module.exports={DEFAULT,validHotkey,loadHotkey,saveHotkey,safeWorldOverlay};
