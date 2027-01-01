import {planCrafts} from './planner.mjs';

export function deficit(plan, byId, now) {
  let total=0, cost=0, chance=null, shared=null;
  const missions=new Map();
  const rows=new Map();
  for (const row of plan.missing) {
    if (!(row.missing>0)) continue;
    total+=row.missing;
    const item=byId.get(row.id);
    const quote=item?.purchase;
    const price=quote?.expires>now && Number.isFinite(quote.unit) && quote.unit>0 ? quote.unit*row.missing : null;
    cost=price!==null && cost!==null && Number.isSafeInteger(cost+price)?cost+price:null;
    const sources=(item?.origins || []).filter(s=>!s.expires || s.expires>now);
    for(const source of sources) {
      if(Number.isFinite(source.chance) && source.chance>0 && source.chance<=100)
        chance=Math.max(chance??0,source.chance);
      if(!source.mission?.startsWith('node:') || !source.rotation || source.chance===0)continue;
      if(!missions.has(source.mission)) missions.set(source.mission,new Set());
      missions.get(source.mission).add(row.id);
    }
    // Routes expect a target stock total, not the extra units to obtain.
    const stockTarget = Number.isSafeInteger(item?.quantity) && item.quantity >= 0 ? item.quantity + row.missing : null;
    rows.set(row.id,{id:row.id,missing:row.missing,price,sources,totalNeeded:Number.isSafeInteger(stockTarget) ? stockTarget : null});
  }
  for(const ids of missions.values()) if(ids.size>1) shared=Math.max(shared??0,ids.size);
  const known=!plan.issues.length && Number.isSafeInteger(total);
  return {rows, total:known?total:null, cost:known?cost:null, chance:known?chance:null, shared:known?shared:null};
}

// Never scan the full catalog for every recipe. Each traversal debits a private stock map.
export function ranked(items,sort,byId,now,scores) {
  if(!sort)return items;
  const score=item=>{
    if(sort==='mastery')return {unmastered:0,mastered:1}[item.mastery?.status]??null;
    if(!item.recipe)return null;
    const plan=planCrafts(byId,[{id:item.id,quantity:1}]);
    const d=deficit(plan,byId,now);
    if(sort==='ready')return d.total===null?null:d.rows.size;
    return d[sort]??null;
  };
  const direction=sort==='chance'||sort==='shared'?-1:1;
  return items.map(item=>{
    const n=score(item);
    scores?.set(item.id,n);
    return {item,n};
  })
    .sort((a,b)=>a.n===null?Number(b.n!==null):b.n===null?-1:direction*(a.n-b.n))
    .map(row=>row.item);
}
