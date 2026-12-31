// Offline, native slot 4 only. Rank, source and scenario are separate gates.
// References and pinned slot ID: features/build_completeness/BUILD_STATISTICS.md.
import {normalized} from './combat-effects.mjs';
const frames=new Set(['/lotus/powersuits/antimatter/anti','/lotus/powersuits/antimatter/novaprime']);
const abilityId='/lotus/powersuits/antimatter/abilities/molecularprimeability';
export const primeGroup='Молекулярный Заряд';
export function molecularPrime(gear,data,rows,mods,choice){
  if(!frames.has(normalized(gear.id)))return null;
  const bound=choice?.gear===gear&&choice?.id===gear.id;
  const slot=bound&&['native','replaced'].includes(choice.slot)?choice.slot:'unknown';
  const skip=reason=>({slot,reason,rows:[]});
  if(slot==='replaced')return skip('Четвёртая способность заменена. Штатная волна не рассчитывается.');
  if(!Array.isArray(data?.abilities)||!data.abilities.includes(abilityId))return skip('В справочнике не подтверждён ID четвёртой способности.');
  if(gear.setup?.rank!==30)return skip('Для расчёта укажи ранг Новы 30: здесь проверен только максимальный ранг способности.');
  if(slot!=='native')return skip('Укажи, какая способность стоит в четвёртом слоте.');
  const complete=mods.every(m=>!m.partial&&m.terms.length>0);
  const reason=complete?'':'Не все моды и их ранги учтены. Показана только база.';
  const params=[
    ['primeWaveRadius','duration',35,v=>5+5*6*v/100,
      'Волна начинается в 5 м и расширяется на 5 м/с в течение 6 с × длительность. Зона поражения не расширяет волну. Радиус взрыва — другой параметр.'],
    ['primeSlow','strength',50,v=>Math.min(75,0.5*v),
      'При обычной настройке управления короткое нажатие замедляет врагов. Половина силы способностей, максимум 75%.'],
    ['primeSpeed','strength',50,v=>Math.min(75,0.5*v),
      'При обычной настройке управления удержание ускоряет врагов. Половина силы способностей, максимум 75%.']
  ];
  return {slot,reason,rows:params.map(([key,parent,base,formula,note])=>{
    const input=rows.find(r=>r.key===parent);
    return {key,base,after:complete&&Number.isFinite(input?.after)?formula(input.after):null,
      terms:input?.terms??[],note:reason?reason+' '+note:note};
  })};
}
