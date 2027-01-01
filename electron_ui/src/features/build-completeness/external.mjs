import {newSlot,indexIds,resolveId,polarities,maxBytes,readDraft,validate} from './model.mjs';
import {baseCapacity} from './equipment.mjs';
import {sourceType} from './source.mjs';

// A user-triggered bookmark reads the open page’s visible Copy link only.
// No cookies, hidden app state, outgoing requests or code from the pasted text.
function copySelection(){
  if(!['https://overframe.gg','https://www.overframe.gg'].includes(location.origin)||!/^\/build\/[1-9]\d*(?:\/|$)/.test(location.pathname))return;
  const links=[...document.querySelectorAll('a[href]')].filter(a=>a.getClientRects().length>0 &&
    getComputedStyle(a).visibility==='visible' && !a.closest('[hidden],[inert],[aria-hidden="true"]') &&
    a.origin===location.origin && /^\/build\/new\/[1-9]\d*(?:\/|$)/.test(a.pathname) && /^\?bs=[^&#\s]+$/.test(a.search));
  const options=[...new Set(links.map(a=>a.origin+a.pathname+a.search))];
  if(options.length!==1)return alert('Открой публичный билд и дождись единственной видимой ссылки Copy. Данные не скопированы.');
  const url=location.origin+location.pathname, copy=options[0];
  const title=(document.querySelector('h1')?.innerText??'').trim().slice(0,200);
  const formas=document.title.match(/^(\d+) Forma\b/i)?.[1];
  const text=url+'\nTT-COPY:'+JSON.stringify({copy,title,formas:formas?Number(formas):null});
  if(text.length>65536)return alert('Ссылка Copy слишком длинная.');
  const manual=()=>prompt('Скопируй для Tenno Trade',text);
  try{navigator.clipboard.writeText(text).then(()=>alert('Билд скопирован для Tenno Trade'),manual);}catch{manual();}
}
export const bookmark='javascript:'+encodeURIComponent('('+copySelection.toString()+')()');
const pol={any:'universal',m:'madurai',v:'vazarin',n:'naramon',z:'zenurik',u:'unairu',p:'penjaga',b:'umbra',a:'universal','':'none'};
const polarity=x=>typeof x==='string'?(Object.hasOwn(pol,x)?pol[x]:Object.hasOwn(polarities,x)?x:null):null;
const ref=x=>typeof x==='string' && !x.startsWith('/')?'/Lotus/'+x:x;
const integer=(n,max)=>Number.isInteger(n)&&n>=0&&n<=max;
const safe=x=>String(x??'').replace(/[\x00-\x1f]/g,' ').trim();
const fold=s=>safe(s).toLowerCase().replace(/[-_ ]+/g,' ');
function byName(catalog,kind,name){
  const found=[...catalog.values()].filter(item=>item.kind===kind &&
    [item.name_en,item.name_ru,item.name].some(v=>v && fold(v)===fold(name)));
  return found.length===1?found[0].id:null;
}

async function unpack(code){
  const bytes=Uint8Array.from(atob(code.slice(1).replaceAll('-','+').replaceAll('_','/')),c=>c.charCodeAt(0));
  let stream=new Blob([bytes]).stream();
  if(code[0]==='z')stream=stream.pipeThrough(new DecompressionStream('deflate-raw'));
  const chunks=[];
  let size=0;
  for await(const chunk of stream){
    if((size+=chunk.length)>maxBytes)throw Error('Слишком большая ссылка Alan.Games.');
    chunks.push(chunk);
  }
  return JSON.parse(await new Blob(chunks).text());
}
function alan(data){
  if(data?.v!==1||!Array.isArray(data.s)||data.s.length>16)throw Error('Неизвестный формат Alan.Games.');
  const types={warframe:['aura','exilus'],primary:['exilus'],secondary:['exilus'],melee:['stance','exilus'],
    companion:[],companionWeapon:['posture'],archwing:[],archgun:[],archmelee:[],exalted:['stance','exilus']};
  const prefix=types[data.k??'warframe'];
  if(!Array.isArray(prefix))throw Error('Неизвестный класс Alan.Games.');
  const slots=data.s.map(([key,rank,p],i)=>{
    const n=i-prefix.length;
    const slot=prefix[i]??(n<(data.k==='companion'?10:8)?'normal-'+n:i===12?'aura2':'arcane-'+i);
    return {slot,id:key?ref(key):'',rank,p:polarity(p)};
  });
  return {id:ref(data.f),name:data.n,rank:30,boosted:[0,1].includes(data.r)?data.r===1:null,slots,
    notes:[data.h&&'Helminth '+JSON.stringify(data.h),data.a&&'Осколки '+JSON.stringify(data.a)].filter(Boolean)};
}
function arsenyx(data,variantIndex){
  const doc=data?.buildData,variant=doc?.variants?.[variantIndex];
  if(variantIndex && !variant)throw Error('Указанный вариант Arsenyx не найден.');
  const d=variant?{...doc,...variant}:doc;
  if(d?.version!==1||!d.slots||Object.keys(d.slots).length>32)throw Error('Неизвестная версия Arsenyx.');
  const notes=[];
  for(const [key,title] of Object.entries({shards:'Осколки',helminth:'Helminth',incarnonPerks:'Инкарнон',
    incarnonEnabled:'Инкарнон включён',riven:'Разлом',progenitor:'Прародитель'})){
    const value=d[key];
    if(value!=null && (typeof value!=='object'||Object.values(value).some(Boolean)))notes.push(title+' '+JSON.stringify(value));
  }
  if(doc.variants?.length)notes.push('Вариант Arsenyx · '+(variant?.label || (variantIndex+1))+' из '+doc.variants.length);
  for(const a of d.arcanes??[])if(a?.arcane)notes.push('Мистификатор · '+a.arcane.name+' · '+a.rank+' · '+a.arcane.uniqueName);
  const slots=[];
  for(const slot of new Set([...Object.keys(d.slots),...Object.keys(d.formaPolarities??{})])){
    const x=d.slots[slot], raw=d.formaPolarities?.[slot];
    // Arsenyx uses universal for a blank socket, any for universal Forma.
    const p=raw==='universal'?'none':polarity(raw);
    if(x?.riven||x?.mod?.isRiven)notes.push('Разлом · '+slot+' '+JSON.stringify(x.riven??x.mod));
    if(x?.mod && (!x.mod.uniqueName || !integer(x.rank,15))){
      notes.push([slot,x.mod.name,x.mod.uniqueName,x.rank,p].join(' · '));continue;
    }
    slots.push({slot:slot==='aura-0'?'aura':slot==='aura-1'?'aura2':slot,id:x?.mod?.uniqueName??'',rank:x?.rank??0,p});
  }
  const crimson=(d.shards??[]).map(x=>{
    if(x?.color!=='crimson'||typeof x.tauforged!=='boolean')return null;
    const key=x.stat==='Ability Strength'?'strength':x.stat==='Ability Duration'?'duration':null;
    return key?{key,value:x.tauforged?15:10}:null;
  }).filter(Boolean);
  return {crimson,id:data.item?.uniqueName,name:data.name,forma:data.formaCount,boosted:d.hasReactor,slots,notes};
}
function overframe(url,lines,catalog){
  let name=decodeURIComponent(new URL(url).pathname.split('/')[3]??'');
  let forma=null,rank=null,boosted=null;
  const notes=[],slots=[];
  let next=0;
  for(const line of lines.map(safe).filter(Boolean)){
    // Only explicit rank labels. The number above a rendered card may be drain.
    const match=line.match(/^(.+?)\s+(?:rank|ранг)\s*:?\s*(\d{1,2})$/iu);
    if(match){
      const id=byName(catalog,'mod',match[1]);
      const socket=catalog.get(id)?.socket;
      if(id && (socket!=='normal'||next<8) && ['normal','aura','stance'].includes(socket)){
        slots.push({slot:socket==='normal'?'normal-'+next++:socket,id,rank:Number(match[2]),p:null});
        continue;
      }
    }
    const [label,value,r,p]=line.split('|').map(safe);
    if(label==='item'){name=value;continue;}
    if(label==='forma' && value){forma=Number(value);continue;}
    if(label==='rank' && value){rank=Number(value);continue;}
    if(label==='boost'){boosted=value==='1'?true:value==='0'?false:null;continue;}
    const where=/^[1-8]$/.test(label)?'normal-'+(Number(label)-1):label;
    const id=value && byName(catalog,'mod',value);
    if(!id||!r||!/^\d+$/.test(r)){notes.push(line);continue;}
    slots.push({slot:where,id,rank:Number(r),p:polarity(p)});
  }
  if(!slots.some(s=>s.id))throw Error('Дополни выделение строками вида 1 | Serration | 10 | madurai. Для спецслотов укажи aura, stance или exilus.');
  return {id:byName(catalog,'equipment',name),name,slots,rank,forma,boosted,notes};
}
export async function readExternal(text,catalog,request){
  if(typeof text!=='string'||new TextEncoder().encode(text).length>maxBytes)throw Error('Импорт ограничен 256 КБ.');
  const [url,...lines]=text.trim().split(/\r?\n/);
  if(lines.length>500 && sourceType(url)==='Overframe')throw Error('Выдели только список модов.');
  const kind=sourceType(url);
  if(!kind)return readDraft(text,catalog);
  if(lines.length && kind!=='Overframe')throw Error('Вставь одну полную ссылку.');
  const u=new URL(url);
  const data=kind==='Alan.Games'?alan(await unpack(u.hash.slice(3))):
    kind==='Arsenyx'?arsenyx(await request(u.pathname.split('/')[2]),Number(u.searchParams.get('v')??0)):
    lines.length===1 && lines[0].startsWith('TT-COPY:')?(await import('./overframe-copy.mjs')).fromCopy(lines[0].slice(8),catalog):overframe(url,lines,catalog);
  const ids=indexIds(catalog.values()), id=resolveId(data.id,ids), item=catalog.get(id);
  if(item?.kind!=='equipment'||!Array.isArray(item.sockets))throw Error('Снаряжение отсутствует в локальном каталоге. Проверь название или обнови справочник.');
  const setup={rank:integer(data.rank,40)?data.rank:null,mastery:null,
    boosted:typeof data.boosted==='boolean'?data.boosted:null,forma:integer(data.forma,999)?data.forma:null};
  const slots=Array.from({length:8+item.sockets.length},newSlot);
  const used=new Set();
  for(const row of data.slots){
    const special=row.slot==='aura2'?(item.sockets.filter(s=>s==='aura').length===2?item.sockets.lastIndexOf('aura'):-1):item.sockets.indexOf(row.slot);
    const i=/^normal-[0-9]$/.test(row.slot)?Number(row.slot.at(-1)):special<0?-1:8+special;
    if(i<0||i>=slots.length||(/^normal-/.test(row.slot)&&i>=8&&item.sockets[i-8]!=='normal')||used.has(i)||!integer(row.rank,15)){
      if(row.id||row.p)data.notes.push([row.slot,row.id,row.rank,row.p].join(' · '));
      continue;
    }
    used.add(i);
    slots[i]={id:resolveId(row.id,ids),rank:row.id?row.rank:0,polarity:row.p};
  }
  const gear={id,setup,slots,capacity:null};
  gear.capacity=baseCapacity(gear,item);
  const source={url,notes:data.notes.map(safe)};
  if(kind==='Overframe' && !slots.some(s=>s.id))throw Error('Не удалось разместить моды. Проверь номера 1–8 и названия спецслотов.');
  if(data.crimson?.length && item.category==='Warframes')source.shards={id,terms:data.crimson};
  if(!source.notes.every(s=>s.length<=4096)||source.notes.length>80)
    throw Error('Слишком много дополнительных данных. Оставь только нужные строки.');
  const build={name:safe(data.name||item.name_ru||item.name_en||kind).slice(0,80),equipment:[gear],source};
  if(new TextEncoder().encode(JSON.stringify(build,null,2)).length>maxBytes-1024)throw Error('Слишком большой билд.');
  return validate(build);
}
