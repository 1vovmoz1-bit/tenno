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
