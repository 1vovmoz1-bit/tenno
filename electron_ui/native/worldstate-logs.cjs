'use strict';
/** Single UTF-8 diagnosis file shared by the frozen Python engine and Electron.
 * This module never accepts arbitrary messages, paths, URLs, or HTTP bodies.
 */
const fs=require('node:fs');
const path=require('node:path');
const os=require('node:os');

const NAME='worldstate.txt';
const MAX_BYTES=2*1024*1024;
const BACKUPS=2;
const FIELDS=new Set(['stage','result','error_type','code','mode','version','frozen','engine_found','elapsed_ms']);
const SAFE=/[^\p{L}\p{N} _.,:;=|+\-\/()]/gu;
function folder(env=process.env,platform=process.platform,home=os.homedir()){
  if(env.LOCALAPPDATA)return path.join(env.LOCALAPPDATA,'TennoTrade','logs');
  return platform==='win32'?path.join(home,'AppData','Local','TennoTrade','logs'):
    path.join(home,'.local','share','TennoTrade','logs');
}
function location(base=folder()){return path.join(base,NAME);}
function clean(value){
  // Only values from constant enums or locally calculated numbers should be passed.
  return String(value).replace(/[\r\n\0]/g,' ').replace(SAFE,'_').slice(0,100);
}
function append(event,fields={},file=location()){
  const name=clean(event).replace(/ /g,'_');
  const line=new Date().toISOString()+' | electron_'+name+Object.entries(fields)
    .filter(([key,value])=>FIELDS.has(key)&&value!==undefined&&value!==null)
    .map(([key,value])=>' | '+key+'='+clean(value)).join('')+'\n';
  try{
    fs.mkdirSync(path.dirname(file),{recursive:true});
    const size=fs.existsSync(file)?fs.statSync(file).size:0;
    if(size+Buffer.byteLength(line,'utf8')>MAX_BYTES){
      fs.rmSync(file+'.'+BACKUPS,{force:true});
      for(let i=BACKUPS;i>1;i--){if(fs.existsSync(file+'.'+(i-1)))fs.renameSync(file+'.'+(i-1),file+'.'+i);}
      if(fs.existsSync(file))fs.renameSync(file,file+'.1');
    }
    fs.appendFileSync(file,line,'utf8');
    return true;
  }catch{return false;}
}
function allText(file=location()){
  // Oldest first for chronology.  Bound total size, so no giant renderer IPC.
  const parts=[];
  for(const variant of [file+'.2',file+'.1',file]){
    try{
      const buf=fs.readFileSync(variant);
      parts.push(buf.subarray(-MAX_BYTES).toString('utf8'));
    }catch(e){if(e.code!=='ENOENT')throw e;}
  }
  return parts.join('\n').trim()+'\n';
}
module.exports={folder,location,append,allText,NAME};
