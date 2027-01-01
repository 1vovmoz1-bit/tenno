import {validSource} from './source.mjs';
import {baseCapacity} from './equipment.mjs';
import {capacity,evaluate} from './engine.mjs';
import {call} from '../planning-bridge.mjs';

export const polarities = {
  none:'Без полярности', madurai:'V · Мадурай', vazarin:'D · Вазарин', naramon:'— · Нарамон',
  zenurik:'= · Зенурик', unairu:'◇ · Унайру', penjaga:'Y · Пенджага', umbra:'✥ · Умбра',
  universal:'✦ · Универсальная'
};
export const newSlot = () => ({id:'', rank:0, polarity:null});
export const newBuild = () => ({name:'', equipment:[]});
const storageKey = 'tenno.builds.v1';
export const maxBytes = 256 * 1024;
const shape = (row, fields) => row && typeof row === 'object' && !Array.isArray(row)
  && Object.keys(row).length === fields.length && fields.every(key => Object.hasOwn(row,key));
const validId = id => typeof id === 'string' && /^\/Lotus\/[^\s\x00-\x1f]{1,592}$/u.test(id);
// Mirror _normalized_ref for lookup only. Keep the actual catalog spelling in
// builds, farm recipes, and reserve requests. Synthetic #9 IDs stay opaque.
const assetKey = id => validId(id) ? id.toLowerCase().replace(/^\/lotus\/storeitems\//, '/lotus/') : id;
export const indexIds = items => new Map(Array.from(items, item => [assetKey(item.id), item.id]));
export const resolveId = (id, ids) => ids.get(assetKey(id)) ?? id;

// Operate on a validated draft, never on a saved record or the user's file.
export function resolveBuildIds(build, ids) {
  for (const gear of build.equipment) {
    gear.id = resolveId(gear.id, ids);
    for (const slot of gear.slots) slot.id = resolveId(slot.id, ids);
  }
  return build;
}

export function resolveTargets(goals, ids) {
  const resolved = new Map();
  for (const row of goals) {
    const id = resolveId(row.id, ids);
    resolved.set(id, Math.max(resolved.get(id) ?? 0, row.quantity));
  }
  return Array.from(resolved, ([id,quantity]) => ({id,quantity}));
}
const integer = (n, max) => Number.isSafeInteger(n) && n >= 0 && n <= max;
function checkItem(id, kind, catalog, rank) {
  const item = catalog?.get(id);
  if (!validId(id) || (catalog && item?.kind !== kind))
    throw new Error('В билде есть неизвестный предмет или перепутаны мод и снаряжение. Проверь каталог.');
  if (kind === 'mod' && (!integer(rank,15) || (item?.max_rank != null && rank > item.max_rank)))
    throw new Error('Недопустимый ранг мода.');
}
// Clicks can find a free special slot. Explicit drops must use the exact target.
export function placement(item,gear,mod,catalog,preferred,exact=false) {
  if (!gear || gear.id!==item?.id || !mod || gear.slots.some(s=>s.id && catalog.get(s.id)?.family===mod.family)) return -1;
  const fits=i=>!gear.slots[i]?.id && compatible(item,mod,i);
  if (fits(preferred)) return preferred;
  if (!exact) {
    for(let i=0;i<8+(item.sockets?.length ?? 0);i++) if(fits(i)) return i;
  }
  return -1;
}

// Legacy Beginner/Intermediate cards share a title. Keep the full card's
// identity and stock, never credit a weaker variant as a max-rank copy.
export function libraryCards(rows) {
  const cards=new Map();
  const legacy=row=>/\/(beginner|intermediate)\//i.test(row.id);
  for(const row of rows) {
    const key=row.kind==='mod' && row.name_en ?
      JSON.stringify([row.name_en,row.family,row.fits,row.group,row.requires,row.excludes]) : row.id;
    const previous=cards.get(key);
    if(!previous || (legacy(previous)!==legacy(row) ? legacy(previous) : previous.max_rank<row.max_rank))
      cards.set(key,row);
  }
  return [...cards.values()];
}

export function socketAt(item, index) {
  return index < 8 ? 'normal' : item?.sockets?.[index-8];
}

export function compatible(item, mod, index) {
  if (!integer(index,15) || !item?.group || !Array.isArray(item.tags) ||
      !Array.isArray(mod?.requires) || !Array.isArray(mod.excludes) ||
      !Array.isArray(item.accepts) || !Array.isArray(item.sockets)) return false;
  if (item?.kind!=='equipment' || mod?.kind!=='mod' || !mod.fits || !mod.family ||
      !item.accepts?.includes(mod.fits) || !integer(mod.max_rank,15) ||
      !Number.isInteger(mod.base_drain) || !mod.polarity) return false;
  if (mod.group!==item.group || (mod.requires?.length && !mod.requires.some(t=>item.tags?.includes(t))) ||
      mod.excludes?.some(t=>item.tags?.includes(t))) return false;
  const socket=socketAt(item,index);
  const special=socket==='aura' || socket==='stance';
  if ((mod.base_drain<0)!==special || !(mod.polarity==='aura' && socket==='aura' ||
      Object.hasOwn(polarities,mod.polarity) && !['none','universal'].includes(mod.polarity))) return false;
  return !!socket && (mod.socket===socket || (mod.socket==='utility' && ['normal','exilus'].includes(socket)));
}

function checkSlot(item,slot,i,catalog,families) {
  const mod=catalog.get(slot.id);
  if (!compatible(item,mod,i)) throw new Error('Мод несовместим с предметом или слотом '+(i+1)+'.');
  if (!slot.polarity) throw new Error('Укажи полярность слота '+(i+1)+'.');
  if (families.has(mod.family)) throw new Error('Повторяющиеся или конфликтующие моды.');
  families.add(mod.family);
}

const nullableInteger=(n,max)=>n===null || integer(n,max);
const validPolarity=p=>p===null || (typeof p==='string' && Object.hasOwn(polarities,p));
function validSetup(value) {
  return shape(value,['rank','mastery','boosted','forma']) &&
    nullableInteger(value.rank,40) && nullableInteger(value.mastery,40) &&
    nullableInteger(value.forma,999) && (value.boosted===null || typeof value.boosted==='boolean');
}

function checkLayout(gear,catalog) {
  const item=catalog.get(gear.id);
  if (!item.accepts?.length || !item.sockets || !integer(item.max_capacity,80))
    throw new Error('Тип снаряжения не подтверждён каталогом.');
  if (gear.setup && (gear.capacity==null || gear.capacity!==baseCapacity(gear,item)))
    throw new Error('Проверь ранг, мастерство и усиление в настройках ёмкости.');
  if (!integer(gear.capacity,item.max_capacity))
    throw new Error('Настрой ёмкость снаряжения.');
  if (gear.slots.length>8+item.sockets.length) throw new Error('Слишком много слотов.');
  const families=new Set();
  gear.slots.forEach((slot,i)=>{
    if (!slot.id) return;
    checkSlot(item,slot,i,catalog,families);
  });
  if (!families.size) return;
  const result=capacity(gear,gear.slots.map(slot=>({drain:slot.id?null:0})),catalog);
  if (result.drain===null) throw new Error('Не удалось проверить стоимость модов.');
  if (result.drain>gear.capacity+result.bonus) throw new Error('Превышена ёмкость снаряжения.');
}

export function validate(build, catalog) {
  if (!(shape(build,['name','equipment']) || (shape(build,['name','equipment','source']) && validSource(build.source))) || typeof build.name !== 'string'
      || !build.name.trim() || build.name.length > 80 || /[\x00-\x1f]/.test(build.name))
    throw new Error('Укажи название билда до 80 символов.');
  if (!Array.isArray(build.equipment) || !build.equipment.length || build.equipment.length > 16)
    throw new Error('Добавь снаряжение. В билде может быть до 16 предметов.');
  const seen=new Set();
  for (const gear of build.equipment) {
    if (!(shape(gear,['id','capacity','slots']) ||
          (shape(gear,['id','capacity','slots','setup']) && validSetup(gear.setup))) || !Array.isArray(gear.slots) || gear.slots.length > 16
        || !(gear.capacity === null || integer(gear.capacity,999)))
      throw new Error('Проверь ёмкость и слоты снаряжения.');
    checkItem(gear.id,'equipment',catalog);
    if (catalog && seen.has(gear.id)) throw new Error('Снаряжение уже добавлено.');
    seen.add(gear.id);
    for (const slot of gear.slots) {
      if (!(shape(slot,['id','polarity','rank']) ||
            (shape(slot,['id','polarity','rank','original']) && validPolarity(slot.original))) ||
          !validPolarity(slot.polarity))
        throw new Error('Проверь полярность и поля слота.');
      if (slot.id !== '') checkItem(slot.id,'mod',catalog,slot.rank);
      else if (slot.rank !== 0) throw new Error('У пустого слота не может быть ранга.');
    }
    if (catalog) checkLayout(gear,catalog);
  }
  return build;
}
// Inventory evaluation alone is not proof that the loadout is playable.
// Keep an invalid draft editable, but do not allocate stock to illegal slots or
// expose a completion, purchase or reserve plan until it passes the same rules as save.
export function evaluateDraft(build,snapshot,now) {
  const catalog=new Map((snapshot.items ?? []).map(item=>[item.id,item]));
  let invalid='';
  if(build.equipment.length) {
    try {validate(build,catalog);} catch(e) {invalid=e.message;}
  }
  if(!invalid) return {...evaluate(build,snapshot,now),invalid};

  const blocked=[];
  const equipment=build.equipment.map(gear=>{
    const item=catalog.get(gear.id), families=new Set(), rejected=new Map();
    blocked.push(rejected);
    const slots=gear.slots.map((slot,i)=>{
      if(!slot.id) return slot;
      try {
        checkItem(slot.id,'mod',catalog,slot.rank);
        checkSlot(item,slot,i,catalog,families);
        return slot;
      } catch(e) {
        rejected.set(i,e.message);
        return {...slot,id:'',rank:0};
      }
    });
    return {...gear,slots};
  });
  const result=evaluate({...build,equipment},snapshot,now);
  blocked.forEach((rejected,i)=>{
    const row=result.equipment[i];
    for(const [j,invalidReason] of rejected) {
      row.slots[j]={status:'unknown',invalidReason,stale:false,platinum:null,
        ownedRank:null,purchaseRank:null,endo:null,credits:null,drain:null};
    }
    if(rejected.size) {
      row.drain=null;
      row.forma=null;
      const item=catalog.get(build.equipment[i].id);
      if(!item || [...rejected.keys()].some(j=>['aura','stance'].includes(socketAt(item,j))))row.bonus=null;
    }
  });
  return {...result,invalid,platinum:null,endo:null,credits:null,missing:[],needs:{}};
}

function versionOf(build) {
  if(build.source)return 3;
  return build.equipment.some(g=>g.setup || g.slots.some(s=>Object.hasOwn(s,'original'))) ? 2 : 1;
}
export function exportBuild(build) {
  validate(build);
  const text=JSON.stringify({version:versionOf(build),build},null,2);
  if (new TextEncoder().encode(text).length>maxBytes) throw new Error('Билд превышает 256 КБ.');
  return text;
}

// Only structural errors block preview. Never remove unknown entries from a draft.
export function readDraft(text,catalog) {
  if (!(catalog instanceof Map) || typeof text !== 'string' || new TextEncoder().encode(text).length > maxBytes)
    throw new Error('Нужны каталог и файл JSON до 256 КБ.');
  let value;
  try { value=JSON.parse(text); } catch { throw new Error('Ошибка в синтаксисе JSON.'); }
  if (!shape(value,['version','build']) || ![1,2,3].includes(value.version))
    throw new Error('Поддерживается только JSON Tenno Trade v1, v2 или v3.');
  const build=validate(value.build);
  if (value.version!==versionOf(build)) throw new Error('Поля билда не соответствуют версии JSON.');
  return resolveBuildIds(build,indexIds(catalog.values()));
}

export function importBuild(text,catalog) {
  return validate(readDraft(text,catalog),catalog);
}

export function copyName(name,rows) {
  const taken=new Set(rows.map(row=>row.build.name));
  for (let n=1;;n++) {
    const suffix=' · копия'+(n>1?' '+n:'');
    const candidate=name.slice(0,80-suffix.length).trimEnd()+suffix;
    if (!taken.has(candidate)) return candidate;
  }
}

// Re-read before writing. A corrupt library or a newer edit in another window must survive.
export function openLibrary(storage) {
  let saved = storage.getItem(storageKey);
  let rows = saved === null ? [] : JSON.parse(saved);
  if (!Array.isArray(rows) || !rows.every(row => (shape(row,['id','build']) ||
      (shape(row,['id','build','updatedAt']) && integer(row.updatedAt,8640000000000000))) &&
      typeof row.id === 'string' && row.id && validate(row.build)) ||
      new Set(rows.map(row=>row.id)).size !== rows.length) throw new Error('Повреждён список билдов.');

  function find(id) {
    const row=rows.find(row=>row.id===id);
    if (!row) throw new Error('Билд не найден.');
    return row;
  }
  function write(id,build) {
    if (id) find(id);
    const next=rows.filter(row=>row.id!==id);
    if (build) {
      id ||= crypto.randomUUID();
      next.unshift({id,build,updatedAt:Date.now()});
    }
    const raw=JSON.stringify(next);
    if (storage.getItem(storageKey)!==saved) throw new Error('Список изменился. Открой вкладку заново.');
    storage.setItem(storageKey,raw);
    saved=raw;
    rows=next;
    return id;
  }
  return {
    list: () => structuredClone(rows),
    save(id,build,catalog) {
      return write(id,importBuild(exportBuild(build),catalog));
    },
    rename(id,name) {
      write(id,validate({...find(id).build,name:name.trim()}));
    },
    remove(id) {
      find(id);
      write(id,null);
    }
  };
}

export async function loadSnapshot(request=call, args={}) {
  const parts=[];
  let cursor;
  do {
    const page=await request('build_snapshot',cursor ? {cursor} : args);
    parts.push(page.text);
    cursor=page.cursor;
  } while (cursor);
  return JSON.parse(parts.join(''));
}

// Farm goals require an absolute count, not the lower bound of a partial snapshot.
const stockCount = item => item?.stacks_complete === false ? null :
  item?.stacks?.reduce((sum,stack)=>sum+stack.quantity,0) ?? null;

// Farm targets are absolute inventory totals, whereas missing is a delta.
// Include copies at unsuitable ranks in the baseline to avoid losing the deficit.
export function farmTargets(previous, missing, catalog) {
  const ids = indexIds(catalog.values());
  const goals = new Map(resolveTargets(previous,ids).map(row=>[row.id,row.quantity]));
  for (const {id,quantity} of resolveTargets(missing,ids)) {
    const have = stockCount(catalog.get(id));
    if (have === null) continue;
    const total = have + quantity;
    if (total > 999999999) throw new Error('Превышен предел количества цели фарма.');
    goals.set(id,Math.max(total,goals.get(id) ?? 0));
  }
  return Array.from(goals,([id,quantity])=>({id,quantity}));
}

// #9's original encyclopedia excludes mods. Only hydrate absent goals, on demand.
export async function addBuildGoals(data, goals, load=ids=>loadSnapshot(call,{ids})) {
  const known = indexIds(data.items);
  const absent = indexIds(goals.filter(row=>validId(row.id) && !known.has(assetKey(row.id))));
  const ids = [...absent.values()];
  // Keep even long, non-ASCII asset paths below the bridge request limit.
  for (let i=0; i<ids.length; i+=64) {
    const snapshot = await load(ids.slice(i,i+64));
    for (const item of snapshot.items) {
      if (absent.delete(assetKey(item.id))) data.items.push({...item, owned:stockCount(item),
        price:null, sources:item.sources ?? [], category:item.kind==='mod'?'Моды':item.category});
    }
  }
  return data;
}

export function reserveRows(build, report, keys, equipped={}) {
  if(report.invalid) return [];
  const rows = new Map();
  function take(id, result, rank) {
    if (!['ready','upgrade'].includes(result.status)) return;
    const key = keys?.[id]?.[rank ?? 'none'];
    if (!key) return;
    const row = rows.get(key) ?? {id,rank,quantity:0};
    row.quantity++;
    rows.set(key,row);
  }
  build.equipment.forEach((gear,i)=>{
    const part=report.equipment[i];
    take(gear.id,part,null);
    gear.slots.forEach((slot,j)=>{
      const result=part.slots[j];
      if (Number.isInteger(result.ownedRank)) take(slot.id,result,result.ownedRank);
    });
  });
  // Fitted copies are already protected by #1. Reserve only the rest.
  return [...rows.values()].map(row=>({...row,
    quantity:row.quantity-(equipped[row.id]?.[row.rank] ?? 0)
  })).filter(row=>row.quantity>0);
}

export function swapMods(gear,catalog,from,to) {
  const item=catalog.get(gear.id), source=gear.slots[from], target=gear.slots[to];
  if (!integer(from,15) || from===to || !source?.id || !compatible(item,catalog.get(source.id),to) ||
      (target?.id && !compatible(item,catalog.get(target.id),from))) return false;
  while (gear.slots.length<=to) gear.slots.push(newSlot());
  const {id,rank}=gear.slots[to];
  Object.assign(gear.slots[to],{id:source.id,rank:source.rank});
  Object.assign(source,{id,rank});
  return true;
}
