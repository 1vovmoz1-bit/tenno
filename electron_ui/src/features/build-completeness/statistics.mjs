import {combine,healthDamage} from './combat-effects.mjs';
// Read-only projection. The caller supplies the existing slot validator and a
// revision-pinned fact table. Quantities, ownership, prices and capacity are
// deliberately not inputs to a theoretical loadout comparison.
import {bleedMods, normalized, perImpact, chanceTier, fulminMode, fulmin, hasteSource} from './combat-effects.mjs';
import {molecularPrime,primeGroup} from './nova-prime.mjs';
import {modeName} from '../../catalog-combat.mjs';
export const labels={
  primeWaveRadius:['Конечный радиус волны',' м'],primeSlow:['Замедление · нажатие','%'],primeSpeed:['Ускорение · удержание','%'],
  health:['Здоровье',''],shields:['Щиты',''],armor:['Броня',''],energy:['Энергия',''],sprint:['Спринт','×'],
  strength:['Сила способностей','%'],duration:['Длительность','%'],radius:['Зона поражения','%'],efficiency:['Энергоэффективность','%'],
  crit:['Шанс критического удара','%'],critMult:['Критический множитель','×'],status:['Шанс статуса','%'],
  speed:['Скорость атаки','/с'],multi:['Мультивыстрел','×'],mag:['Магазин',''],reload:['Перезарядка',' с'],
  healthHit:['Оценка по здоровью без крита',''],statusShot:['Обычных статусов за выстрел',''],
  shot:['Выстрел без крита',''],meanShot:['Средний выстрел с критами',''],
  batteryCapacity:['Запас аккумулятора',''],rechargeDelay:['Задержка до восстановления',' с'],rechargeRate:['Восстановление заряда','/с'],
  meanHit:['Средний урон одного попадания',''],
  critTier:['Гарантированная ступень крита',''],critNext:['Шанс следующей ступени крита','%'],
  statusMin:['Гарантированные обычные статусы',''],statusNext:['Шанс ещё одного статуса','%'],
  bleedOnImpact:['Шанс Разреза при статусе Удар','%'],forcedImpact:['Гарантированный Удар вблизи','%'],
  windup:['Подготовка тяжёлой атаки',' с'],blockAngle:['Угол блока','°'],followThrough:['Сквозной урон в ближнем бою','%'],
  heavy:['Тяжёлая атака · база',''],projectileSpeed:['Скорость снаряда',' м/с'],chargeTime:['Время зарядки',' с'],
  fallStart:['Начало падения урона',' м'],fallEnd:['Конец падения урона',' м'],fallLoss:['Максимальное снижение урона','%'],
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
export function equipmentStats(gear,catalog,facts,canFit,attackIndex=0,context={}){
  const item=catalog.get(gear.id),data=facts?.equipment?.[normalized(gear.id)]||{};
  const isFrame=item?.category==='Warframes', isBody=isFrame||['Pets','Sentinels'].includes(item?.category);
  const attacks=list(data.attacks), index=Number.isInteger(attackIndex)&&attacks[attackIndex]?attackIndex:0;
  const attack=attacks[index], raw=isBody?data:{...data,...attack};
  const modeId=fulminMode(gear.id,attack), scopedGun=['Primary','Secondary'].includes(item?.category) &&
    (attack?.discreteShot===true||!!modeId);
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
    const rec={i,id:s.id,rank:r,label:pretty(m),text,terms:[],state:'',partial:false};
    mods.push(rec);
    if(!m||m.kind!=='mod'){rec.state='Мод не найден';continue}
    if(!Number.isInteger(r)||r<0||!Number.isInteger(m.max_rank)||r>m.max_rank){rec.state='Неизвестный ранг';continue}
    if(!canFit(item,m,i)||seen.get(m.family)>1){rec.state='Конфликт слота';continue}
    const rules=facts?.mods?.[normalized(m.id)], unknown=classification(text,m);
    if(!rules||m.socket==='aura'||m.socket==='stance'){rec.state=unknown;continue}
    if(bleedMods.has(normalized(m.id))&&Array.isArray(rules._bleedOnImpact)){
      const arr=rules._bleedOnImpact;
      if(scopedGun&&!referenceOnly&&arr.length===m.max_rank+1&&Number.isFinite(arr[r])&&arr[r]>=0&&arr[r]<=50){
        rec.perImpact=arr[r];rec.state='Учтено';
      }else rec.state='Вне расчёта · нет подтверждённого профиля или ранга';
      continue;
    }
    let part=!!rules._part;
    for(const [field,arr] of Object.entries(rules)){
      if(field[0]==='_')continue;
      const key=field==='bowSpeed'?'speed':field;
      // Do not mix revisions/rank ceilings or extrapolate a missing rank line.
      if(arr.length!==m.max_rank+1||!Number.isFinite(arr[r])||!inScope(key)){part=true;continue}
      const value=arr[r]*(field==='bowSpeed'&&raw.bow?2:1);
      const term={i,sourceId:m.id,rank:r,label:rec.label,key,value};
      (bonuses[key]??=[]).push(term);rec.terms.push(term);
    }
    rec.partial=part;
    rec.state=rec.terms.length?(part?'Частично · '+unknown:'Учтено'):unknown;
  }
  if(isFrame && context.shards?.id===gear.id){
    for(const {key,value} of context.shards.terms){
      (bonuses[key]??=[]).push({i:null,sourceId:gear.id,label:'Багровый осколок'+(value===15?' · Тау':''),key,value});
    }
  }
  const speedBeforeHaste=(bonuses.speed??[]).reduce((a,t)=>a+t.value,0);
  if(modeId&&context.hasteSource&&Number.isFinite(raw.speed)){
    const h=context.hasteSource;
    (bonuses.speed??=[]).push({i:null,sourceId:h.abilityId,gearId:h.id,label:'Висп Прайм · Резервуар ускорения',key:'speed',value:h.value});
  }
  const sum=k=>(bonuses[k]??[]).reduce((s,t)=>s+t.value,0);
  const factor=k=>Math.max(0,1+sum(k)/100);
  const rows=[];
  const row=(key,base,after,terms=bonuses[key]??[],group='Основное',note='')=>{
    rows.push({key,label:labels[key][0],unit:labels[key][1],base:base??null,
      after:!referenceOnly&&Number.isFinite(after)?after:null,terms,group,
      note:note||(referenceOnly?'Справочная база: расчёт модов для этого режима не подтверждён.':
        !Number.isFinite(after)?'Не подтверждено исходное значение для выбранного ранга или режима.':'')});
  };
  let prime=null;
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
        row(key,100,after,undefined,context.shards?.id===gear.id?'Способности · моды и осколки':'Способности · вклад модов',
          key==='efficiency'&&val!==after?'До ограничения: '+format(val,'%'):'');
      }
      prime=molecularPrime(gear,data,rows,mods,context.primeChoice);
      if(prime)for(const r of prime.rows)row(r.key,r.base,r.after,r.terms,primeGroup,r.note);
      notes.push('Множители способностей рассчитаны от 100%. Пассивы, арканы и внешние усиления не включены.');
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
    if(normalized(gear.id)===fulmin){
      const battery=raw.battery||{}, verified=mods.every(m=>!m.partial&&(m.terms.length||Number.isFinite(m.perImpact)));
      for(const key of ['batteryCapacity','rechargeDelay','rechargeRate']){
        const base=battery[key],final=verified&&Number.isFinite(base)?base:null;
        row(key,base,final,[],'Аккумулятор Фульмин Прайм',
          final==null?'Нет подтверждённого итога для этой сборки. Обычная формула перезарядки здесь не применяется.':
          'Базовые параметры аккумулятора. Восстановление начинается после задержки; это не смена магазина.');
      }
    }
    for(const key of ['projectileSpeed','chargeTime','fallStart','fallEnd','fallLoss','windup','blockAngle','followThrough','heavy']){
      if(!Number.isFinite(raw[key]))continue;
      const untouched=!mods.length&&!context.hasteSource&&!referenceOnly;
      const name=['windup','blockAngle','followThrough','heavy'].includes(key)?'Ближний бой · справочник':'Траектория выбранной атаки';
      row(key,raw[key],untouched?raw[key]:null,[],name,untouched?'Базовое значение WFCD для выбранного профиля.':
        'Базовое значение WFCD. Влияние сборки на этот параметр не проверено; итог не подменён базой.');
    }
    const ordinaryInstance=scopedGun||attack?.ordinaryInstance===true;
    if(ordinaryInstance&&!referenceOnly){
      for(const [key,min,next,group] of [['crit','critTier','critNext','Ступени крита'],['status','statusMin','statusNext','Статусы за одно попадание']]){
        const parent=rows.find(r=>r.key===key);
        if(!parent)continue;
        const b=chanceTier(parent.base),a=chanceTier(parent.after);
        row(min,b?.min,a?.min,parent.terms,group,key==='crit'?'Ступень 0: обычное попадание, 1: жёлтый крит, 2: оранжевый, 3 и выше: красный.':
          'На одно обычное попадание, без принудительных эффектов. Конкретный тип статуса и его урон здесь не рассчитываются.');
        row(next,b?.next,a?.next,parent.terms,group,'Каждые 100% дают одну полную ступень; остаток — вероятность ещё одной.');
      }
    }
    if(scopedGun&&!referenceOnly){
      if(modeId==='fulmin:semi'){
        const close=context.closeRange===true;
        row('forcedImpact',close?100:null,close?100:null,[],'Эффекты попадания',
          close?'Выбрано попадание вблизи: полуавтоматический режим гарантирует Удар независимо от обычного шанса статуса.':
          'Дистанция не задана. Гарантия Удара действует только при попадании вблизи; вне этой зоны вероятность обычного Удара здесь не вычисляется.');
      }
      for(const rec of mods.filter(m=>Number.isFinite(m.perImpact))){
        const speed=rows.find(r=>r.key==='speed');
        const before=perImpact(rec.perImpact,Number.isFinite(raw.speed)?raw.speed*Math.max(0,1+speedBeforeHaste/100):null);
        // Unknown/conditional weapon slots might change fire rate. A partial
        // fire-rate estimate must not silently decide a hard threshold.
        const unknownSpeed=mods.some(m=>m!==rec&&(m.partial||!m.terms.length));
        const proc=unknownSpeed?null:perImpact(rec.perImpact,speed?.after);
        const term={i:rec.i,sourceId:rec.id,rank:rec.rank,label:rec.label,key:'bleedOnImpact',value:rec.perImpact};
        rec.terms.push(term);
        row('bleedOnImpact',0,proc,[term,...(speed?.terms||[])],'Эффекты попадания',
          'Только дополнительный Разрез от этого мода на одно событие Удар. Без мода: 0%. Это не шанс статуса оружия и не урон в секунду. '+
          (proc==null?'Для порога не подтверждена скорострельность.':
          'Базовый шанс на ранге '+rec.rank+': '+format(rec.perImpact,'%')+'. Скорость строго ниже 2,5/с удваивает шанс. '+
          (context.hasteSource&&before!=null?'Без ускорения: '+format(before,'%')+'; с ускорением: '+format(proc,'%')+'.':'')));
      }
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
      if(ordinaryInstance&&!referenceOnly){
        const c=rows.find(r=>r.key==='crit'),m=rows.find(r=>r.key==='critMult');
        const mean=(d,k)=>Number.isFinite(d)&&Number.isFinite(c?.[k])&&c[k]>=0&&Number.isFinite(m?.[k])&&m[k]>=1
          ?d*(1+c[k]/100*(m[k]-1)):null;
        row('meanHit',mean(base,'base'),mean(total,'after'),[...terms,...(c?.terms||[]),...(m?.terms||[])],
          'Одно попадание','Урон × [1 + шанс крита / 100 × (крит. множитель − 1)]. Только одно обычное попадание в корпус, без мультивыстрела, комбо, статусов, цели и дистанции.');
      }
      for(const [k,b,a,t] of split)row(k,b,a,t,'Вклад типов до сочетания стихий');
      if(ordinaryInstance&&!referenceOnly){
        const combined=combine(Object.fromEntries(split.map(([k,,a])=>[k,a])),terms);
        const initial=combine(raw.parts,[]);
        if(combined){
          for(const k of new Set([...Object.keys(initial),...Object.keys(combined)])){
            if(!labels[k]||physical.includes(k)||!(combined[k]||initial[k]))continue;
            rows.push({key:'combined_'+k,label:labels[k][0],unit:'',base:initial[k]??0,after:combined[k]??0,
              terms,group:'После сочетания стихий',note:'По порядку первых модов. Встроенные стихии в конце — огонь, холод, электричество, токсин. Только учтённые эффекты.'});
          }
          if(context.target)row('healthHit',healthDamage(initial,context.target),healthDamage(combined,context.target),terms,
            'Выбранная цель','Один прямой удар по здоровью. При броне между 0 и 2700 это модельная оценка, а не проверенный игровой урон. Принятый множитель: 1 − 0,9 × √(броня / 2700). Без щитов, критов и особой защиты.');
        }else notes.push('Порядок нескольких стихий в одном слоте не подтверждён.');
      }
      notes.push('Строки урона попадания и его типов относятся к одному попаданию без крита и мультивыстрела. Основной и радиальный урон не складываются. Урон периодических статусов, броня цели и сочетание стихий в эту сумму не входят.');
    }
    if(referenceOnly)notes.push('Только справочная база: применение модов к этому режиму не подтверждено.');

  }
  if(!referenceOnly && index===0 && attack?.discreteShot===true){
    const find=k=>rows.find(r=>r.key===k), d=find('dmg'), n=find('multi'), c=find('crit'), m=find('critMult');
    if(d&&n){
      const status=find('status');
      if(status && [status.base,status.after,n.base,n.after].every(Number.isFinite))
        row('statusShot',status.base*n.base/100,status.after*n.after/100,[...status.terms,...n.terms],
          'Один выстрел','Среднее число обычных статусов, если все снаряды попали. Гарантированные эффекты оружия не включены.');
      const parts=[...d.terms,...n.terms], product=(...args)=>args.every(Number.isFinite)?args.reduce((a,b)=>a*b,1):null;
      const shot=k=>product(d[k],n[k]);
      row('shot',shot('base'),shot('after'),parts,'Один выстрел',
        'Урон одного снаряда × среднее число снарядов: '+format(d.after)+' × '+format(n.after)+'. Все снаряды попали в корпус на дистанции без падения урона.');
      // Tier t contributes 1+t*(multiplier-1). Interpolating between adjacent
      // integer tiers gives the same expectation without capping chance at 100%.
      if(c&&m){
        const expected=k=>Number.isFinite(c[k])&&c[k]>=0&&Number.isFinite(m[k])&&m[k]>=1
          ?product(shot(k),1+c[k]/100*(m[k]-1)):null;
        row('meanShot',expected('base'),expected('after'),[...parts,...c.terms,...m.terms],'Один выстрел',
          expected('after')===null?'Среднее не рассчитано: не подтверждены входные значения для обычного попадания в корпус.':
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
  return {id:gear.id,label:pretty(item),rows,mods,notes,isBody,prime,referenceOnly,modeId,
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

// Project one editing revision only. Source frames are calculated once before targets.
// Scenario flags are transient editor inputs, not changes to the saved build.
export function loadoutStats(equipment,catalog,facts,canFit,attackById={},scenario={}){
  const gear=list(equipment),reports=new Array(gear.length);
  const calc=(g,ctx)=>equipmentStats(g,catalog,facts,canFit,attackById[g.id],ctx);
  for(const [i,g] of gear.entries())if(catalog.get(g.id)?.category==='Warframes')reports[i]=calc(g,{primeChoice:scenario.primeChoice,shards:scenario.shards});
  const source=hasteSource(gear,reports,facts,catalog);
  const modes=gear.map(g=>{
    if(normalized(g.id)!==fulmin||!catalog.has(g.id))return null;
    const attacks=list(facts?.equipment?.[fulmin]?.attacks),n=attackById[g.id];
    const a=Number.isInteger(n)&&attacks[n]?attacks[n]:attacks[0];
    return Number.isFinite(a?.speed)?fulminMode(g.id,a):null;
  });
  const hasteAvailable=!source.reason&&modes.some(Boolean);
  const closeRangeAvailable=modes.includes('fulmin:semi');
  const hasteActive=hasteAvailable&&scenario.haste===true,closeRangeActive=closeRangeAvailable&&scenario.closeRange===true;
  for(const [i,g] of gear.entries())if(!reports[i])reports[i]=calc(g,{target:scenario.target,hasteSource:hasteActive&&modes[i]?source:null,closeRange:closeRangeActive});
  return {reports,coverage:loadoutCoverage(reports),scenario:{hasteAvailable,hasteActive,closeRangeAvailable,closeRangeActive,
    reason:source.reason||(!hasteAvailable?'Выбери подтверждённый режим Фульмин Прайм.':'')}};
}
