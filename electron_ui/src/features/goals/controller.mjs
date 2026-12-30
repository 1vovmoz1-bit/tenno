import {call} from '../planning-bridge.mjs';
import {openLibrary} from '../build-completeness/model.mjs';
import {createCollectionAdapter} from '../collection-crafting/adapter.mjs';
import {ids,plan} from './engine.mjs';

const key='tenno.goals.v1';
const validBudget=n=>n===null || (Number.isSafeInteger(n) && n>=0);
function preferences(raw) {
  if (raw===null) return {order:[...ids],paused:{},budget:null,buildId:'',masteryId:''};
  try {
    const p=JSON.parse(raw);
    if (Array.isArray(p.order) && p.order.length===ids.length && ids.every(id=>p.order.includes(id))
        && typeof p.masteryId==='string' && typeof p.buildId==='string' && validBudget(p.budget)
        && p.paused && Object.keys(p.paused).every(id=>ids.includes(id))) return p;
  } catch { /* Keep the original value untouched. */ }
  throw new Error('Не удалось прочитать цели. Исходные данные сохранены.');
}

async function applyMarks(data,storage) {
  const rows=data.items.filter(i=>i.masteryable);
  const collection=createCollectionAdapter({profile:'desktop',storage,readItems:()=>rows.map(item=>({
    ...item,kind:'item',mastery:{source:'XPInfo',status:item.mastered==null?'unknown':item.mastered?'mastered':'unmastered'}
  }))});
  const result=await collection.load();
  if (!result.writable) data.warnings.push('Ручные отметки коллекции недоступны.');
  rows.forEach((row,i)=>{
    const {source,status}=result.items[i].mastery;
    if (source==='manual') {
      row.mastered=status==='mastered';
      row.manual=true;
    }
  });
}

export function controller(storage,request) {
  let last;
  return async function load(change={}) {
    const raw=storage.getItem(key);
    const prefs=preferences(raw);
    const args={};
    if (change.move) {
      const i=prefs.order.indexOf(change.move), j=i+change.delta;
      if (i>=0 && Math.abs(change.delta)===1 && prefs.order[j])
        [prefs.order[i],prefs.order[j]]=[prefs.order[j],prefs.order[i]];
    }
    let moneyAction = change.startMoney === true ? 'start' : null;
    if (change.toggle) {
      const goal=last?.goals.find(g=>g.id===change.toggle);
      if (!goal) throw new Error('Обнови список целей.');
      const {id,done,total,unit}=goal;
      if (goal.paused) delete prefs.paused[id];
      else prefs.paused[id]={done,total,unit};
      if (id==='money') moneyAction=goal.paused?'resume':'pause';
    }
    if ('budget' in change) {
      if (!validBudget(change.budget)) throw new Error('Укажи целый неотрицательный лимит.');
      prefs.budget=change.budget;
    }
    let saved=[],libraryIssue=false;
    try { saved=openLibrary(storage).list(); }
    catch { libraryIssue=true; }
    prefs.buildId=change.buildId || prefs.buildId || saved[0]?.id || '';
    prefs.masteryId=change.masteryId || prefs.masteryId;
    const build=saved.find(r=>r.id===prefs.buildId)?.build;
    if (build) args.build=build;
    args.masteryId=prefs.masteryId;
    if (moneyAction) await request('goal_money',{action:moneyAction});
    const data=await request('goal_snapshot',args);
    if (libraryIssue) data.warnings.push('Не удалось прочитать сохранённые билды.');
    else if (!build && prefs.buildId) data.warnings.push('Выбранный билд удалён. Выбери другой.');
    await applyMarks(data,storage);
    prefs.masteryId ||= data.defaultMasteryId || '';
    const result=plan(data,prefs,build);
    // Recalculate from local data only when a previously usable quote or order expires.
    const expiry=[data.ordersExpire];
    for (const row of [...data.sales,...data.items]) {
      if (!row.stale && row.price>0) expiry.push(row.expires);
    }
    for (const item of data.build?.items || [])
      for (const quote of item.prices || []) if (!quote.stale) expiry.push(quote.at+data.build.price_ttl);
    const now=Date.now()/1000;
    result.expires=Math.min(...expiry.filter(t=>Number.isFinite(t) && t>now),
      // Re-read even if a fissure or the inventory expired while IPC was in flight.
      Number.isFinite(data.sourceExpires)?Math.max(now,data.sourceExpires):Infinity);
    prefs.masteryId=result.masteryId;
    if (storage.getItem(key)!==raw) throw new Error('Цели изменились. Пересчитай план.');
    const next=JSON.stringify(prefs);
    if (Object.keys(change).length && next!==raw) storage.setItem(key,next);
    last={...result,buildId:build?prefs.buildId:'',builds:saved.map(row=>({id:row.id,name:row.build.name}))};
    return last;
  };
}

let desktop;
export function loadGoals(change) {
  desktop ??= controller(window.localStorage,call);
  return desktop(change);
}
