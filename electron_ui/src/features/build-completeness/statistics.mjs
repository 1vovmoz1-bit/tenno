// Read-only projection. The caller supplies the existing slot validator and a
// revision-pinned fact table. Quantities, ownership, prices and capacity are
// deliberately not inputs to a theoretical loadout comparison.
import {modeName} from '../../catalog-combat.mjs';
export const labels={
  health:['Здоровье',''],shields:['Щиты',''],armor:['Броня',''],energy:['Энергия',''],sprint:['Спринт','×'],
  strength:['Сила способностей','%'],duration:['Длительность','%'],radius:['Зона поражения','%'],efficiency:['Энергоэффективность','%'],
  crit:['Шанс критического удара','%'],critMult:['Критический множитель','×'],status:['Шанс статуса','%'],
  speed:['Скорость атаки','/с'],multi:['Мультивыстрел','×'],mag:['Магазин',''],reload:['Перезарядка',' с'],
  shot:['Выстрел без крита',''],meanShot:['Средний выстрел с критами',''],
  dmg:['Урон выбранной атаки',''],reach:['Дальность',' м'],combo:['Время комбо',' с'],
  impact:['Удар',''],puncture:['Пронзание',''],slash:['Разрез',''],heat:['Огонь',''],cold:['Холод',''],
  electricity:['Электричество',''],toxin:['Токсин',''],radiation:['Радиация',''],magnetic:['Магнит',''],
  blast:['Взрыв',''],gas:['Газ',''],viral:['Вирус',''],corrosive:['Коррозия',''],void:['Бездна',''],tau:['Тау',''],true:['Истинный','']
};
const body=['health','shields','armor','energy','sprint'], abilities=['strength','duration','radius','efficiency'];
const combat=['crit','critMult','status','speed','multi','mag','reload','reach','combo'];
const physical=['impact','puncture','slash'], elemental=['heat','cold','electricity','toxin','radiation','magnetic','corrosive'];
const flat=new Set(['reach','combo']);
const f=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2});
export const format=(num,unit='')=>num==null?'—':f.format(num)+unit;
export const delta=(key,value)=>(value>=0?'+':'')+format(value,flat.has(key)?labels[key][1]:'%');
const normalized=id=>typeof id==='string'?id.toLowerCase().replace(/^\/lotus\/storeitems\//,'/lotus/'):'';
const pretty=item=>item?.name_ru||item?.name_en||item?.name||'Неизвестный предмет';
const list=(v)=>Array.isArray(v)?v:[];
// Only apply generic direct-hit mod arithmetic to explicitly identified ordinary attacks.
// Explosions, clouds, Incarnon, combo/slam and unfamiliar labels stay reference-only.
const direct=new Set(['Normal Attack','Single Pellet','Buckshot','Auto','Primary','Full Auto Mode',
  'Semi-Auto','Semi-Auto Mode','Semi','Burst','Burst Shot','Beam','Quick Shot','Fully Spooled',
  'Charged Shot','Uncharged Shot','Rocket Impact','Single Rocket Impact','Grenade Impact','Projectile Impact']);
const clean=v=>typeof v==='string'?v.replace(/<[^>]*>/g,'').replace(/\\n/g,'\n').trim():'';
function explain(m,r){
  const ru=list(m?.stats_ru?.[r]), en=list(m?.stats_en?.[r]);
  return (ru.length?ru:en.length?en:[m?.description_ru||m?.description_en]).map(clean).filter(Boolean);
}
function classification(text,mod){
  if(mod?.socket==='aura')return 'Аура отряда';
  if(mod?.socket==='stance')return 'Стойка и комбо';
  if(/\/sets\//i.test(mod?.id||''))return 'Эффект комплекта';
  if(/(?:on (?:kill|hit|cast|reload|ability|critical|headshot|weak point)|while |per status|stack|при |после |за кажд|стак|суммир|накаплив|пока )/iu.test(text.join(' ')))return 'Условный эффект';
  return 'Вне расчёта';
}
export function equipmentStats(gear,catalog,facts,canFit,attackIndex=0){
  const item=catalog.get(gear.id),data=facts?.equipment[normalized(gear.id)]||{};
  const isFrame=item?.category==='Warframes', isBody=isFrame||['Pets','Sentinels'].includes(item?.category);
  const attacks=list(data.attacks), index=Number.isInteger(attackIndex)&&attacks[attackIndex]?attackIndex:0;
  const attack=attacks[index], raw=isBody?data:{...data,...attack};
  const referenceOnly=!isBody&&(!attack||!direct.has(attack.name));
  // Root multishot is the primary weapon's number of projectiles, not that of its alt-fire.
  if(!isBody && index!==0)delete raw.multi;
  const knownRank=Number.isSafeInteger(gear.setup?.rank)?gear.setup.rank:null;
  const referenceRank=knownRank??30, notes=[],mods=[],bonuses=Object.create(null), seen=new Map();
  for(const slot of gear.slots){
    const family=catalog.get(slot.id)?.family;
    if(family)seen.set(family,(seen.get(family)||0)+1);
  }
  const inScope=k=>isBody?body.includes(k)||(isFrame&&abilities.includes(k)):
    !referenceOnly && (combat.includes(k)?Number.isFinite(raw[k]):
      Number.isFinite(raw.dmg)&&(k==='dmg'||(physical.includes(k)&&raw.parts?.[k]>0)||elemental.includes(k)));
  for(const [i,s] of gear.slots.entries()){
    if(!s.id)continue;
    const m=catalog.get(s.id),r=s.rank,text=explain(m,r);
    const rec={i,rank:r,label:pretty(m),text,terms:[],state:'',partial:false};
    mods.push(rec);
    if(!m||m.kind!=='mod'){rec.state='Мод не найден';continue}
    if(!Number.isInteger(r)||r<0||!Number.isInteger(m.max_rank)||r>m.max_rank){rec.state='Неизвестный ранг';continue}
    if(!canFit(item,m,i)||seen.get(m.family)>1){rec.state='Конфликт слота';continue}
    const rules=facts?.mods[normalized(m.id)], unknown=classification(text,m);
    if(!rules||m.socket==='aura'||m.socket==='stance'){rec.state=unknown;continue}
    let part=!!rules._part;
    for(const [field,arr] of Object.entries(rules)){
      if(field[0]==='_')continue;
      const key=field==='bowSpeed'?'speed':field;
      // Do not mix revisions/rank ceilings or extrapolate a missing rank line.
      if(arr.length!==m.max_rank+1||!Number.isFinite(arr[r])||!inScope(key)){part=true;continue}
      const value=arr[r]*(field==='bowSpeed'&&raw.bow?2:1);
      const term={i,label:rec.label,key,value};
      (bonuses[key]??=[]).push(term);rec.terms.push(term);
    }
    rec.partial=part;
    rec.state=rec.terms.length?(part?'Частично · '+unknown:'Учтено'):unknown;
  }
  const sum=k=>(bonuses[k]??[]).reduce((s,t)=>s+t.value,0);
  const factor=k=>Math.max(0,1+sum(k)/100);
  const rows=[];
  const row=(key,base,after,terms=bonuses[key]??[],group='Основное',note='')=>{
    rows.push({key,label:labels[key][0],unit:labels[key][1],base:base??null,
      after:!referenceOnly&&Number.isFinite(after)?after:null,terms,group,note});
  };
  if(isBody){
    for(const key of body){
      if(raw[key]==null&&!bonuses[key])continue;
      const base=key==='sprint'||referenceRank===0?raw[key]:
        referenceRank===30?raw.rank30?.[key]:
        raw[key]===raw.rank30?.[key]?raw[key]:null;
      row(key,base,base==null?null:base*factor(key),undefined,'Живучесть и движение',
        base==null&&raw[key]!=null?'На ранге 0: '+format(raw[key]):'');
    }
    if(isFrame){
      for(const key of abilities){
        // Neutral 100% mod indices. Some warframes have passive rank bonuses
        // (e.g. Nidus). Do not present these as the final ability readout.
        const val=100+sum(key), after=key==='efficiency'?Math.min(175,Math.max(0,val)):Math.max(0,val);
        row(key,100,after,undefined,'Способности · вклад модов',
          key==='efficiency'&&val!==after?'До ограничения: '+format(val,'%'):'');
      }
      notes.push('Множители способностей рассчитаны от 100%. Пассивы варфрейма, стоимость поддержания и индивидуальные характеристики умений не моделируются.');
    }
    notes.push(knownRank==null?'Ранг не задан: для сравнения показан ранг 30, настройки билда не меняются.':
      'База соответствует рангу '+knownRank+'. Нет подтверждённых данных для ранга — нет числового итога.');
  } else {
    for(const key of combat){
      const base=raw[key];
      if(base==null&&!bonuses[key])continue;
      const factorValue=factor(key);
      const after=base==null?null:flat.has(key)?Math.max(0,base+sum(key)):
        key==='reload'?(factorValue>0?base/factorValue:null):key==='mag'?Math.max(1,Math.round(base*factorValue)):base*factorValue;
      row(key,base,after,undefined,['mag','reload','reach','combo','multi'].includes(key)?'Параметры оружия':'Параметры выбранной атаки');
    }
    if(raw.dmg!=null&&raw.parts){
      const base=raw.dmg, baseFactor=factor('dmg');
      let total=0;const split=[], typed=new Set([...Object.keys(raw.parts),...elemental.filter(k=>bonuses[k])]);
      for(const key of typed){
        const original=raw.parts[key]??0,added=elemental.includes(key)?base*sum(key)/100:0;
        const value=baseFactor*Math.max(0,original*(physical.includes(key)?factor(key):1)+added);
        total+=value;
        const terms=[...(bonuses.dmg??[]),...(bonuses[key]??[])];
        split.push([key,original,value,terms]);
      }
      const terms=['dmg',...physical,...elemental].flatMap(k=>bonuses[k]||[]);
      row('dmg',base,total,terms,'Урон без крита');
      for(const [k,b,a,t] of split)row(k,b,a,t,'Вклад типов до сочетания стихий');
      notes.push('Строки урона попадания и его типов относятся к одному попаданию без крита и мультивыстрела. Основной и радиальный урон не складываются. Статусы, броня цели и сочетание стихий не моделируются.');
    }
    if(referenceOnly)notes.push('Только справочная база: применение модов к этому режиму не подтверждено.');

  }
  if(!referenceOnly && index===0 && attack?.discreteShot===true){
    const find=k=>rows.find(r=>r.key===k), d=find('dmg'), n=find('multi'), c=find('crit'), m=find('critMult');
    if(d&&n){
      const parts=[...d.terms,...n.terms], product=(...args)=>args.every(Number.isFinite)?args.reduce((a,b)=>a*b,1):null;
      const shot=k=>product(d[k],n[k]);
      row('shot',shot('base'),shot('after'),parts,'Один выстрел',
        'Урон одного снаряда × среднее число снарядов: '+format(d.after)+' × '+format(n.after)+'. Все снаряды попали в корпус на дистанции без падения урона.');
      // Simple expectation only for ordinary yellow crits. If a documented
      // rank changes this to >100%, leave the modded result unknown, not capped.
      if(c&&m){
        const expected=k=>Number.isFinite(c[k])&&c[k]>=0&&c[k]<=100&&Number.isFinite(m[k])&&m[k]>=1
          ?product(shot(k),1+c[k]/100*(m[k]-1)):null;
        row('meanShot',expected('base'),expected('after'),[...parts,...c.terms,...m.terms],'Один выстрел',
          expected('after')===null?'Среднее не рассчитано: нет подтверждённых входных значений или шанс крита выше 100%.':
          'Выстрел без крита × [1 + шанс крита × (крит. множитель − 1)]: '+format(shot('after'))+' × [1 + '+format(c.after)+'% × ('+format(m.after)+' − 1)].');
      }
      notes.push('Выстрел — среднее по многим выстрелам, не гарантированный результат. Без урона статусов, попаданий в уязвимые точки, брони, сопротивлений и падения урона на дистанции.');
    }
  }
  // An admissible percent is not the same thing as a final calculated stat:
  // a companion or intermediate rank can have a known term but no base.
  for(const rec of mods){
    if(rec.terms.length && rec.terms.some(t=>!rows.some(r=>r.key===t.key&&r.after!=null))){
      rec.partial=true;rec.state='Частично · нет итогового значения';
    }
  }
  if(mods.some(m=>m.state!=='Учтено'))notes.push('Числа включают только перечисленные вклады. Всё, что не вошло, раскрыто ниже по слотам.');
  return {id:gear.id,label:pretty(item),rows,mods,notes,isBody,referenceOnly,
    attacks:attacks.map((a,i)=>modeName(a.name,i)),attackIndex:index,
    missing:!Object.keys(data).length,known:mods.filter(m=>m.terms.length>0).length};
}

// Counts refer to installed slots in the selected mode of each piece.
// Separate all three categories so partial slots are never counted twice.
export function loadoutCoverage(reports){
  let full=0,partial=0,unmodeled=0;
  for(const r of reports)for(const m of r.mods){
    if(!m.terms.length)unmodeled++;
    else if(m.partial)partial++;
    else full++;
  }
  return {full,partial,unmodeled,total:full+partial+unmodeled};
}
