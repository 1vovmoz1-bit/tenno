// Explicitly scoped, revision-bound links. IDs are normalized from WFCD uniqueName.
export const wisp='/lotus/powersuits/wisp/wispprime';
export const reservoirs='/lotus/powersuits/wisp/abilities/wispreservoirability';
export const fulmin='/lotus/weapons/tenno/longguns/primefulmin/primefulmin';
export const bleedMods=new Set([
  '/lotus/upgrades/mods/rifle/weaponbleedonimpactprocriflemod',
  '/lotus/upgrades/mods/pistol/weaponbleedonimpactpistolmod'
]);
export const normalized=id=>typeof id==='string'?id.toLowerCase().replace(/^\/lotus\/storeitems\//,'/lotus/'):'';
export const fulminMode=(id,attack)=>normalized(id)===fulmin&&['fulmin:semi','fulmin:auto'].includes(attack?.modeId)?attack.modeId:null;
export function perImpact(percent,speed){
  return Number.isFinite(percent)&&percent>=0&&percent<=50&&Number.isFinite(speed)&&speed>0
    ?percent*(speed<2.5?2:1):null;
}
export function chanceTier(chance){
  if(!Number.isFinite(chance)||chance<0)return null;
  const min=Math.floor(chance/100);
  return {min,next:chance-min*100};
}
export function hasteSource(equipment,reports,facts,catalog){
  const frames=equipment.map((g,i)=>({g,r:reports[i]})).filter(({g})=>catalog.get(g.id)?.category==='Warframes');
  const src=frames.find(({g})=>normalized(g.id)===wisp);
  if(!src)return {reason:'Для этого сценария нужна Висп Прайм.'};
  if(frames.length!==1)return {reason:'В наборе несколько варфреймов: источник ускорения неоднозначен.'};
  if(!facts?.equipment?.[wisp]?.abilities?.includes(reservoirs))return {reason:'В справочнике нет подтверждённого источника ускорения.'};
  if(src.g.setup?.rank!==30)return {reason:'Для проверки максимального ранга «Резервуаров» укажи ранг Висп Прайм 30.'};
  const strength=src.r?.rows.find(r=>r.key==='strength')?.after;
  if(!Number.isFinite(strength)||src.r?.mods.some(m=>m.partial||!m.terms.length))
    return {reason:'Сила Висп Прайм не подтверждена: проверь эффекты и ранги установленных модов.'};
  return {reason:'',id:src.g.id,value:.3*strength,strength,abilityId:reservoirs};
}

// First mod socket wins. Unmodded innate types follow Heat, Cold, Electricity,
// Toxin. Already combined types stay independent (cw-warframe-guides, mod-adv).
const simple=['heat','cold','electricity','toxin'];
const pairs={cold_heat:'blast',electricity_heat:'radiation',heat_toxin:'gas',
  cold_electricity:'magnetic',cold_toxin:'viral',electricity_toxin:'corrosive'};
export function combine(parts,terms){
  const first=new Map();
  for(const term of terms){
    if(simple.includes(term.key) && term.value>0)
      first.set(term.key,Math.min(first.get(term.key)??Infinity,term.i));
  }
  if(new Set(first.values()).size!==first.size)return null;
  const order=simple.filter(k=>parts[k]>0).sort((a,b)=>
    (first.get(a)??100+simple.indexOf(a))-(first.get(b)??100+simple.indexOf(b)));
  const result={...parts};
  for(let i=0;i+1<order.length;i+=2){
    const a=order[i],b=order[i+1],type=pairs[[a,b].sort().join('_')];
    result[type]=(result[type]??0)+parts[a]+parts[b];
    delete result[a];delete result[b];
  }
  return result;
}

// Update 36 standard enemy health only. Excludes exceptional armor curves,
// shields, attenuation, damage over time, forced procs and weak points.
export function healthDamage(parts,target){
  const {armor,type,modifier}=target??{};
  if(!parts || !Number.isFinite(armor)||armor<0||armor>2700||![-50,0,50].includes(modifier)||
    parts.true || parts.void || parts.tau)return null;
  const adjusted=Object.entries(parts).reduce((s,[key,n])=>s+n*(key===type?1+modifier/100:1),0);
  return adjusted*(1-.9*Math.sqrt(armor/2700));
}
