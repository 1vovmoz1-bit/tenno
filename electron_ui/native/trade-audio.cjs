'use strict';
const fs=require('node:fs');
const path=require('node:path');
const {readWave}=require('./trade-notification.cjs');

const DEFAULTS={mode:'both',volume:100,custom:false,filename:''};
function update(previous,{mode=previous.mode,volume=previous.volume,custom=previous.custom}){
  if(!['both','sound','banner','off'].includes(mode)||!Number.isInteger(volume)||
      volume<0||volume>100||typeof custom!=='boolean')throw new Error('Проверь настройки уведомлений.');
  if(custom&&!previous.filename)throw new Error('Сначала выбери WAV.');
  return {...previous,mode,volume,custom};
}

function createTradeAudio(dir,{choose,preview}){
  const settings=path.join(dir,'trade-audio.json');
  const customFile=slot=>path.join(dir,'trade-audio-'+slot+'.wav');
  let current=DEFAULTS,slot=0,pending='',busy=false;
  try{
    const saved=JSON.parse(fs.readFileSync(settings,'utf8'));
    slot=saved.slot===1?1:0;
    const filename=typeof saved.filename==='string'&&fs.existsSync(customFile(slot))
      ?path.basename(saved.filename):'';
    current=update({...DEFAULTS,filename},{...saved,custom:!!filename&&saved.custom});
  }catch{ /* Missing or corrupt settings use the existing built-in sound. */ }
  function save(next,nextSlot=slot){
    try{
      fs.mkdirSync(dir,{recursive:true});
      fs.writeFileSync(settings+'.tmp',JSON.stringify({...next,slot:nextSlot}));
      fs.renameSync(settings+'.tmp',settings);
    }catch{throw new Error('Не удалось сохранить настройки уведомлений.');}
    current=next;
    slot=nextSlot;
  }
  // The dialog owns the path. A renderer may select the draft but cannot
  // supply a filename or read one back beyond its display name.
  const draft=()=>pending?{...current,custom:true,filename:path.basename(pending)}:{...current};
  async function handle(request){
    if(busy)throw new Error('Дождись завершения выбора или сохранения WAV.');
    if(request?.action==='get'){
      pending='';
      return {...current};
    }
    const next=update(draft(),request||{});
    if(request?.action==='preview'){
      if(!next.volume)throw new Error('Громкость установлена на 0 %.');
      await preview(next,pending);
      return next;
    }
    busy=true;
    try{
      if(request?.action==='choose'){
        const source=await choose();
        if(!source)return next;
        if(!path.isAbsolute(source)||/^[/\\]{2}/.test(source)||path.extname(source).toLowerCase()!=='.wav')
          throw new Error('Выбери локальный файл WAV.');
        await readWave(source);
        pending=source;
        return draft();
      }
      if(request?.action!=='save')throw new Error('Неизвестная настройка уведомлений.');
      if(pending){
        // Revalidate after the dialog. Switch slots only after both the
        // private WAV copy and settings persist, leaving the old sound intact on error.
        const bytes=await readWave(pending);
        const old=current.filename&&customFile(slot),nextSlot=1-slot;
        await fs.promises.mkdir(dir,{recursive:true});
        await fs.promises.writeFile(customFile(nextSlot),bytes);
        save(next,nextSlot);
        if(old&&old!==pending)await fs.promises.rm(old,{force:true}).catch(()=>{});
        pending='';
      }else save(next);
      return {...current};
    }catch(error){
      if(error.code)throw new Error('Не удалось прочитать или сохранить WAV.');
      throw error;
    }finally{busy=false;}
  }
  return {handle,get:()=>({...current}),file:()=>customFile(slot)};
}

// Distinct messages from the same user must survive. Keep IDs bounded even if
// the bridge replays an older batch, and never deduplicate manual tests.
function createTradeDelivery(){
  const seen=new Set();
  return (id,mode,isTest=false)=>{
    if(!isTest&&typeof id==='string'&&id){
      if(seen.has(id))return null;
      seen.add(id);
      if(seen.size>256)seen.delete(seen.values().next().value);
    }
    return {banner:isTest||mode==='both'||mode==='banner',sound:isTest||mode==='both'||mode==='sound'};
  };
}

async function chooseTradeWave(desk,dialog){
  const win=desk.win;
  desk.modalPicker=win;
  try{
    const selected=await dialog.showOpenDialog(win,{title:'Звук торгового сообщения',properties:['openFile'],
      filters:[{name:'WAV PCM · до 15 с и 8 МБ',extensions:['wav']}]});
    if(desk.win===win&&!selected.canceled)return selected.filePaths[0];
  }finally{
    desk.modalPicker=null;
    // Allow Windows to restore focus after the modal closes. Never steal it
    // back if the player switched to a different app.
    setTimeout(()=>{if(desk.win===win&&!desk.modalPicker&&!win.isFocused())desk.close();},150);
  }
  return null;
}
module.exports={createTradeAudio,createTradeDelivery,chooseTradeWave};
