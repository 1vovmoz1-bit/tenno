import {loadout} from '../build-completeness/equipment.mjs';
import {call} from '../planning-bridge.mjs';
import {indexIds,openLibrary,resolveBuildIds,validate} from '../build-completeness/model.mjs';
import {createCollectionAdapter} from '../collection-crafting/adapter.mjs';
import {ids,plan,sessionAction} from './engine.mjs';

const key='tenno.goals.v1';
const positive=n=>Number.isSafeInteger(n) && n>0 && n<=999999999;
const currencies=['platinum','credits','endo'];
const validBudget=n=>n===null || (Number.isSafeInteger(n) && n>=0);
function preferences(raw) {
  if (raw===null) return {order:[...ids],paused:{},budget:null,buildId:'',masteryId:''};
  try {
    const p=JSON.parse(raw);
    if (Array.isArray(p.order) && p.order.length===ids.length && ids.every(id=>p.order.includes(id))
        && typeof p.masteryId==='string' && typeof p.buildId==='string' && validBudget(p.budget)
        && (p.targetId===undefined || typeof p.targetId==='string')
        && (p.amount===undefined || positive(p.amount)) && (p.quantity===undefined || positive(p.quantity))
        && (p.currency===undefined || currencies.includes(p.currency))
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
  let last, snapshot, signature, sequence=0;
  return async function load(change={}) {
    const ticket=++sequence;
    const base=snapshot;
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
      if (id==='money' && (!prefs.currency || prefs.currency==='platinum')) moneyAction=goal.paused?'resume':'pause';
    }
    if ('budget' in change) {
      if (!validBudget(change.budget)) throw new Error('Укажи целый неотрицательный лимит.');
      prefs.budget=change.budget;
    }
    for (const key of ['amount','quantity']) if (key in change) {
      if (!positive(change[key])) throw new Error('Введи целое число от 1 до 999 999 999.');
      prefs[key]=change[key];
    }
    if ('currency' in change) {
      if (!currencies.includes(change.currency)) throw new Error('Выбери валюту.');
      prefs.currency=change.currency;
    }
    if (change.targetId) prefs.targetId=change.targetId;
    if (prefs.targetId) args.targetId=prefs.targetId;
    let saved=[],libraryIssue=false;
    try { saved=openLibrary(storage).list(); }
    catch { libraryIssue=true; }
    prefs.buildId=change.buildId || prefs.buildId || saved[0]?.id || '';
    prefs.masteryId=change.masteryId || prefs.masteryId;
    const build=saved.find(r=>r.id===prefs.buildId)?.build;
    if (build) args.build=loadout(build);
    args.masteryId=prefs.masteryId;
    if (moneyAction) await request('goal_money',{action:moneyAction});
    if (base?.versions) args.known=base.versions;
    const reply=await request('goal_snapshot',args);
    if (ticket!==sequence) throw new Error('Цели уже обновляются.');
    const merged={...reply};
    for (const field of ['items','sales','build']) {
      if (!(field in merged) && reply.versions?.[field] && reply.versions[field]===base?.versions?.[field])
        merged[field]=base[field];
    }
    if (!Array.isArray(merged.items) || !Array.isArray(merged.sales) || (reply.versions && !merged.build)) {
      snapshot=undefined;
      throw new Error('Обнови данные целей.');
    }
    // Local preferences and manual mastery marks can change independently of Python.
    const local=JSON.stringify([prefs,saved,libraryIssue,storage.getItem('tenno.collection.mastery.v1.desktop')]);
    const nextSignature=reply.versions && JSON.stringify([local,reply.versions,reply.finance,
      reply.warnings,reply.buyCommitment,reply.verified,reply.ordersExpire,reply.sourceExpires,reply.synced,
      reply.defaultMasteryId,reply.wispId,reply.buildInvalid,reply.balances]);
    if (!Object.keys(change).length && nextSignature && signature===nextSignature && last.expires>Date.now()/1000
        && storage.getItem(key)===raw) {
      if (base.hourly!==reply.hourly) {
        snapshot=merged;
        last={...last,goals:last.goals.map(goal=>goal.id!=='money'?goal:{
          ...goal,actions:goal.actions.map(action=>action.sessionRate?sessionAction(reply.hourly):action)
        })};
      }
      return last;
    }
    // Manual marks must not mutate the cached XPInfo baseline.
    const data={...merged,warnings:[...merged.warnings],items:merged.items.map(row=>({...row}))};
    if (libraryIssue) data.warnings.push('Не удалось прочитать сохранённые билды.');
    else if (!build && prefs.buildId) data.warnings.push('Выбранный билд удалён. Выбери другой.');
    await applyMarks(data,storage);
    prefs.masteryId ||= data.defaultMasteryId || '';
    let checkedBuild=reply.buildInvalid ? undefined : build;
    if (checkedBuild?.equipment.some(gear=>gear.setup || gear.slots.some(slot=>Object.hasOwn(slot,'original')))) {
      // IPC still sends v1 gameplay fields. Recheck the full saved v2 setup
      // against the returned catalog; never silently strip rank/forma rules.
      const rows=data.build?.items ?? [];
      try {
        checkedBuild=resolveBuildIds(structuredClone(checkedBuild),indexIds(rows));
        validate(checkedBuild,new Map(rows.map(item=>[item.id,item])));
      } catch {
        checkedBuild=undefined;
      }
    }
    if (build && !checkedBuild)
      data.warnings.push('Выбранный билд не прошёл проверку актуального каталога. Исправь его в разделе «Билды».');
    const result=plan(data,prefs,checkedBuild);
    // Recalculate from local data only when a previously usable quote or order expires.
    const expiry=[];
    for (const row of [...data.sales,...data.items]) {
      if (!row.stale && row.price>0) expiry.push(row.expires);
    }
    for (const item of data.build?.items || [])
      for (const quote of item.prices || []) if (!quote.stale) expiry.push(quote.at+data.build.price_ttl);
    const now=Date.now()/1000;
    result.expires=Math.min(...expiry.filter(t=>Number.isFinite(t) && t>now),
      Number.isFinite(data.ordersExpire)?Math.max(now,data.ordersExpire):Infinity,
      // Re-read even if a fissure or the inventory expired while IPC was in flight.
      Number.isFinite(data.sourceExpires)?Math.max(now,data.sourceExpires):Infinity);
    prefs.masteryId=result.masteryId;
    if (ticket!==sequence || storage.getItem(key)!==raw) throw new Error('Цели изменились. Пересчитай план.');
    const next=JSON.stringify(prefs);
    if (Object.keys(change).length && next!==raw) storage.setItem(key,next);
    snapshot=reply.versions ? merged : undefined;
    signature=nextSignature;
    last={...result,catalogIncomplete:reply.catalog_incomplete,buildId:build?prefs.buildId:'',builds:saved.map(row=>({id:row.id,name:row.build.name}))};
    return last;
  };
}

let desktop;
export function loadGoals(change) {
  desktop ??= controller(window.localStorage,call);
  return desktop(change);
}
