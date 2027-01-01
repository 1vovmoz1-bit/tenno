import {instance, sample, propertyLine, magnitude} from './rivens.mjs';

export const defaults = () => ({days:30, cycles:5, deviation:10, ceiling:null});
const normalize = value => String(value??'').trim().toLowerCase().replaceAll('ё','е').replace(/[_\s]+/gu,' ');
const types=new Map([['винтовка','rifle'],['дробовик','shotgun'],['пистолет','pistol'],
  ['ближний бой','melee'],['оружие ближнего боя','melee'],['китган','kitgun'],
  ['зоу','zaw'],['арч-пушка','archgun']]);
const family=row=>types.get(normalize(row.family))??normalize(row.family);
const signature = a => JSON.stringify([normalize(a.name),a.positive,a.unit]);
const validNumber = value => Number.isSafeInteger(value) && value>=0;
const weapon = row => normalize(row.weapon);
export const counts = row => {
  const pos=row.attributes.filter(a=>a.positive).length;
  return '+'+pos+' / −'+(row.attributes.length-pos);
};

export function comparable(row){
  return row?.riven_state==='unveiled' && !!weapon(row) && !!normalize(row.family) &&
    validNumber(row.rank) && row.rank<=8 && validNumber(row.cycles) &&
    row.attributes.length>=2 && row.attributes.length<=4 &&
    [2,3].includes(row.attributes.filter(a=>a.positive).length) &&
    row.attributes.filter(a=>!a.positive).length<=1 &&
    new Set(row.attributes.map(a=>normalize(a.name))).size===row.attributes.length;
}

export function sameBase(a,b){
  return !!(comparable(a) && comparable(b) && weapon(a)===weapon(b) &&
    family(a)===family(b) && a.rank===b.rank);
}

export function rollDiff(old,item){
  if(!sameBase(old,item))return [];
  const others=new Map(item.attributes.map(a=>[signature(a),a]));
  const lines=old.attributes.map(a=>{
    const b=others.get(signature(a));
    others.delete(signature(a));
    return {name:a.name,positive:a.positive,before:magnitude(a),after:b?magnitude(b):'—'};
  });
  for(const a of others.values()) lines.push({name:a.name,positive:a.positive,before:'—',after:magnitude(a)});
  return lines;
}

export function validFilter(f){
  return [f.days,f.cycles,f.deviation].every(validNumber) && f.days>=1 && f.days<=365 &&
    f.deviation<=100 && (f.ceiling==null || (validNumber(f.ceiling) && f.ceiling>0));
}

export function exactSample(item,offers,filter,now=Date.now()){
  const byId=new Map();
  for(const row of offers){
    if(!row.id || !validNumber(row.updated) || row.updated>now || !row.price || !validNumber(row.price))continue;
    const prev=byId.get(row.id);
    if(!prev || row.updated>prev.updated || (row.updated===prev.updated && row.source==='wfm'))byId.set(row.id,row);
  }
  const peers=[];
  if(comparable(item) && validFilter(filter)){
    const expected=new Map(item.attributes.map(a=>[signature(a),a.value]));
    for(const row of byId.values()){
      const other=instance(row);
      if(!sameBase(item,other) || other.attributes.length!==expected.size ||
         row.attributes.length!==other.attributes.length || Math.abs(item.cycles-other.cycles)>filter.cycles ||
         now-row.updated>filter.days*86400000 || (filter.ceiling!=null && row.price>filter.ceiling))continue;
      if(other.attributes.every(a=>{
        const value=expected.get(signature(a));
        return value!==undefined && Math.sign(a.value)===Math.sign(value) && Math.abs(a.value-value)*100<=Math.abs(value)*filter.deviation;
      }))peers.push({...row,weapon:item.weapon,attributes:other.attributes.map(a=>({...a,name:item.attributes.find(b=>signature(b)===signature(a)).name}))});
    }
  }
  const result=sample(item,peers,now);
  for(const r of result.rows){
    const row=byId.get(r.id);
    Object.assign(r,{source:row.source,cycles:row.cycles,properties:row.attributes.map(propertyLine)});
  }
  if(result.rows.length<3)result.range=null;
  return result;
}

const watchId = r=>JSON.stringify([r.id,r.price]);
const hits = (watch,offers,now) => exactSample(watch.item,offers.filter(o=>o.source==='wfm'),watch.filter,now).rows;

export function startWatch(item,filter,offers,now){
  const watch={item:instance(item),filter:{...filter},seen:[]};
  watch.seen=hits(watch,offers,now).map(watchId);
  return watch;
}

export function replaceMarket(session,item,incoming,now,disposition){
  const fresh=new Map();
  for(const raw of incoming){
    const row=cleanOffer(raw);
    if(!row || row.source!=='wfm' || weapon(row)!==weapon(item) || row.updated>now)continue;
    if(!fresh.has(row.id)||fresh.get(row.id).updated<row.updated)fresh.set(row.id,row);
  }
  session.quality=Number.isFinite(disposition)&&disposition>0?{weapon:item.weapon,disposition,checked:now}:null;
  session.offers=[...fresh.values(),...session.offers.filter(o=>o.source!=='wfm'||weapon(o)!==weapon(item))];
  const watch=session.watch;
  if(!watch || weapon(watch.item)!==weapon(item))return;
  const seen=new Set(watch.seen);
  const added=hits(watch,session.offers,now).filter(r=>!seen.has(watchId(r)));
  if(!added.length)return;
  watch.seen=[...watch.seen,...added.map(watchId)].slice(-1000);
  session.alert=watch.item.weapon+' · новых совпадений: '+added.length+' · от '+Math.min(...added.map(o=>o.price))+' пл.';
}

function cleanOffer(row){
  if(!row || typeof row.id!=='string' || !row.id.trim() || !validNumber(row.updated) ||
    !validNumber(row.price) || !row.price || !Array.isArray(row.attributes))return null;
  const result=instance(row);
  if(!result.attributes.length || result.attributes.length!==row.attributes.length)return null;
  return {...result,id:row.id.trim(),updated:row.updated,price:row.price,source:row.source==='wfm'?'wfm':'manual'};
}

const storageKey='tenno.riven.explorer.1';
const cleanItems=rows=>Array.isArray(rows)?Array.from(new Map(rows.filter(r=>typeof r?.key==='string' &&
    /^[a-zA-Z0-9_-]{1,120}$/.test(r.key)).map(r=>[r.key,instance(r)])).values()):[];
export function restore(storage){
  let raw={};
  try{raw=JSON.parse((storage??localStorage).getItem(storageKey) || '{}')??{};}
  catch{return {error:true,session:initial()};}
  const session=initial();
  // Game inventory ownership cannot be inferred from this browser profile.
  // Old profiles may contain imported rows: do not restore them or their derivatives.
  session.manual=cleanItems(raw.manual).filter(r=>!r.key.startsWith('import-'));
  const unique=new Map();
  if(Array.isArray(raw.offers)){
    for(const rawOffer of raw.offers){
      const o=cleanOffer(rawOffer);
      if(!o||o.source!=='manual')continue;
      const key=o.source+':'+o.id;
      if(!unique.has(key)||unique.get(key).updated<o.updated)unique.set(key,o);
    }
  }
  session.offers=[...unique.values()];
  const filter={...defaults(),...raw.filter};
  if(validFilter(filter))session.filter=filter;
  session.selected=session.manual.some(x=>x.key===raw.selected)?raw.selected:'';
  session.query=typeof raw.query==='string'?raw.query:'';
  session.previous=session.manual.some(x=>x.key===raw.previous?.key)?instance(raw.previous):null;
  session.pinned=Array.isArray(raw.pinned)?raw.pinned.filter(id=>typeof id==='string'):[];
  return {session,error:false};
}

function initial(){
  return {manual:[],imported:[],offers:[],edits:{},filter:defaults(),query:'',selected:'',previous:null,
    pinned:[],watch:null,alert:'',quality:null};
}

export function persist(session,storage){
  try{
    const manual=session.manual,known=key=>manual.some(row=>row.key===key);
    // Keep only explicit local drafts, manual asking prices and UI preferences.
    const save={manual,offers:session.offers.filter(o=>o.source==='manual'),filter:session.filter,
      selected:known(session.selected)?session.selected:'',previous:known(session.previous?.key)?session.previous:null,
      pinned:session.pinned,query:session.query};
    (storage??localStorage).setItem(storageKey,JSON.stringify(save));return true;
  }
  catch{return false;}
}

// Preserve only the display projection. Never restore inventory/trade authority.
export function syncRivens(session,rows){
  if(session.previous?.key?.startsWith('import-') && !rows.some(r=>r?.key===session.previous.key && !r.uncertain))session.previous=null;
  if(session.selected?.startsWith('import-') && !rows.some(r=>r?.key===session.selected))session.selected='';
  const prior=new Map(session.imported.filter(r=>!r.uncertain).map(r=>[r.key,r]));
  const next=cleanItems(rows);
  const edits={};
  for(const row of next){
    const old=prior.get(row.key);
    if(!old||row.uncertain)continue;
    if(JSON.stringify(old)===JSON.stringify(row) && session.edits[row.key])edits[row.key]=session.edits[row.key];
    if(session.selected===row.key && sameBase(old,row) && old.cycles<row.cycles)session.previous=old;
  }
  session.edits=edits;
  session.imported=next;
}

export function pastedRoll(input,key){
  const row={key,riven_state:'unveiled',attributes:[]};
  const fields={'оружие':'weapon','тип':'family','семейство':'family','ранг':'rank','циклы':'cycles'};
  for(const line of input.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)){
    const header=line.match(/^(оружие|тип|семейство|ранг|циклы)\s*:\s*(.+)$/iu);
    if(header){
      const field=fields[normalize(header[1])];
      if(row[field]!=null)throw Error('Повтор поля «'+header[1]+'».');
      row[field]=['cycles','rank'].includes(field)?(/^\d+$/.test(header[2])?Number(header[2]):NaN):header[2];
      continue;
    }
    const attr=line.match(/^(Бонус|Штраф)\s+([+-−]?\d+(?:[.,]\d+)?)([%xмс]?)\s+(.+)$/iu);
    if(!attr)throw Error('Проверь строку «'+line.slice(0,55)+'».');
    row.attributes.push({positive:normalize(attr[1])==='бонус',name:attr[4],unit:attr[3].toLowerCase(),
      value:Number(attr[2].replace('−','-').replace(',','.'))});
  }
  if(!comparable(row)||row.attributes.some(a=>!Number.isFinite(a.value)||Math.abs(a.value)>=1e9))
    throw Error('Нужны оружие, тип, ранг 0–8, циклы и 2–3 разных бонуса, не более одного штрафа.');
  return instance(row);
}

// Observed WFM magnitudes only. Unknown theoretical limits are never inferred.
export function observedQuality(item,session,now){
  const q=session.quality;
  if(!q||!Number.isFinite(q.disposition)||q.disposition<=0||weapon(q)!==weapon(item)||now<q.checked||now-q.checked>86400000||!comparable(item))return [];
  const matches=session.offers.filter(o=>o.source==='wfm' && sameBase(o,item) && counts(o)===counts(item)
    && now>=o.updated && now-o.updated<=30*86400000);
  const rows=[];
  for(const a of item.attributes){
    const peers=matches.map(o=>o.attributes.find(b=>signature(b)===signature(a)))
      .filter(b=>b && Math.sign(b.value)===Math.sign(a.value));
    if(peers.length<10)continue;
    const values=peers.map(b=>Math.abs(b.value)/q.disposition);
    const lo=Math.min(...values),hi=Math.max(...values);
    if(!Number.isFinite(hi)||!(hi>lo))continue;
    const relative=Math.abs(a.value)/q.disposition;
    const position=relative===lo?0:relative===hi?1:(relative-lo)/(hi-lo);
    const strength=a.positive?position:1-position;
    rows.push({name:a.name,positive:a.positive,count:values.length,
      min:magnitude({...a,value:Math.sign(a.value)*lo*q.disposition}),
      max:magnitude({...a,value:Math.sign(a.value)*hi*q.disposition}),
      score:strength>1?'выше выборки':strength<0?'ниже выборки':Math.round(strength*100)+'%'});
  }
  return rows;
}
