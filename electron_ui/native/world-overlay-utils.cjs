'use strict';
const fs=require('node:fs');
const path=require('node:path');
const DEFAULT='Control+Shift+O';
// Only keys with explicit modifiers are allowed so gameplay movement remains untouched.
function normalizeHotkey(value){
  if(typeof value!=='string'||value.length>40)return '';
  const parts=value.trim().toUpperCase().split('+');
  const key=parts.pop();
  if(!/^(?:[A-Z]|F(?:[1-9]|1[0-2]))$/.test(key))return '';
  const mods=parts.map(part=>part==='CTRL'?'CONTROL':part);
  if(new Set(mods).size!==mods.length || !mods.includes('CONTROL') || !mods.includes('SHIFT') ||
     mods.some(mod=>!['CONTROL','SHIFT','ALT'].includes(mod)))return '';
  const normalized=(mods.includes('ALT')?'Control+Alt+Shift+':'Control+Shift+')+key;
  return normalized==='Control+Shift+R'?'':normalized;
}
function rebindHotkey({value,old,other,active,register,save,unregister}){
  const key=normalizeHotkey(value);
  if(!key)return {ok:false,error:'Нужно Ctrl+Shift и буква или F1–F12. Ctrl+Shift+R открывает награды.'};
  if([].concat(other).includes(key))return {ok:false,error:'Сочетание назначено другому оверлею'};
  if(key===old && active)return {ok:true,hotkey:key};
  if(!register(key))return {ok:false,error:'Сочетание занято другой программой'};
  try{save(key);}
  catch{unregister(key);return {ok:false,error:'Не удалось сохранить клавишу'};}
  if(active && old!==key)unregister(old);
  return {ok:true,hotkey:key};
}
const validHotkey=value=>!!normalizeHotkey(value);
const GUIDE_DEFAULT='Control+Shift+G';
const DESK_DEFAULT='Control+Shift+T';
function hotkeyFile(kind){
  if(kind==='desk')return 'trade-desk-hotkey.json';
  return kind?'guide-hotkey.json':'world-overlay-hotkey.json';
}
function loadHotkey(dir,kind=false){
  const fallback=kind==='desk'?DESK_DEFAULT:kind?GUIDE_DEFAULT:DEFAULT;
  try{
    const value=JSON.parse(fs.readFileSync(path.join(dir,hotkeyFile(kind)),'utf8')).hotkey;
    return normalizeHotkey(value)||fallback;
  }catch{return fallback;}
}
function saveHotkey(dir,value,kind=false){
  if(!validHotkey(value))throw new Error('invalid_overlay_hotkey');
  fs.mkdirSync(dir,{recursive:true});
  const dest=path.join(dir,hotkeyFile(kind));
  const temp=dest+'.tmp';
  fs.writeFileSync(temp,JSON.stringify({hotkey:value}),'utf8');
  fs.renameSync(temp,dest);
}
function safeWorldOverlay(payload,now=Math.floor(Date.now()/1000)){
  const cycles=(Array.isArray(payload?.cycles)?payload.cycles:[])
    .filter(x=>['earth','cetus','vallis','cambion'].includes(x?.key))
    .map(x=>{
      const expiry=Number(x.expiry);
      const state=String(x.state||'').trim().slice(0,30);
      const fresh=Number.isFinite(expiry)&&expiry>now&&state&&state!=='Нет данных'&&state!=='Неизвестно';
      return {key:x.key,name:String(x.name||'').slice(0,50),
        state:fresh?state:'Неизвестно',
        expiry:fresh?expiry:null};
    });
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
module.exports={DEFAULT,DESK_DEFAULT,GUIDE_DEFAULT,normalizeHotkey,rebindHotkey,validHotkey,loadHotkey,saveHotkey,safeWorldOverlay};
