import {section,recipe,mastery as masteryLink,farm,market,inventory,buildLink} from './handoff.mjs';
import {planCrafts} from '../collection-crafting/planner.mjs';
import {collectionName} from '../collection-crafting/labels.mjs';
import {evaluate} from '../build-completeness/engine.mjs';
import {indexIds,resolveBuildIds} from '../build-completeness/model.mjs';

const defaults = {money:'Заработать платину',wisp:'Собрать предмет или ресурс',mastery:'Повысить мастерство',build:'Укомплектовать билд'};
export const ids = Object.keys(defaults);
const count = n => Number.isSafeInteger(n) && n >= 0;
const search = item => [item?.name_ru,item?.name_en,item?.name,...(item?.aliases || [])].filter(Boolean).join(' ');
const label = collectionName;
const amount = n => n.toLocaleString('ru-RU');

// The running clock changes only this line, never the resource allocation.
export function sessionAction(hourly) {
  const detail=count(hourly)||hourly>0?
    'Текущая сессия · '+hourly+' пл./ч выручки до расходов. В прогресс входят только обмены.':
    'Темп неизвестен. Запусти сессию, чтобы сравнить выручку и активное время.';
  return {kind:'farm',title:'Провести сессию фарма',detail,search:'',sessionRate:true,links:[section('sessions','Открыть сессии')]};
}

// All debits below live for one calculation. Never send allocations back to the bridge.
export function plan(data, prefs, build) {
  const items = new Map(data.items.map(item => [item.id,item]));
  const stock = new Map(data.items.map(item => [item.id,data.verified && count(item.free) ? item.free : null]));
  const targetId = prefs.targetId || data.wispId || '';
  const picked = items.get(targetId);
  const currency=prefs.currency || 'platinum', earned=currency==='platinum';
  const limit=prefs.amount ?? 500, quantity=prefs.quantity ?? 1;
  const titles={...defaults,wisp:picked?'Собрать '+label(picked):defaults.wisp,
    money:earned?defaults.money:currency==='credits'?'Накопить кредиты':'Накопить эндо'};
  const choices=data.items.filter(row=>row.targetable || row.recipe || row.id===targetId)
    .map(row=>({id:row.id,name:label(row),search:search(row)})).sort((a,b)=>a.name.localeCompare(b.name,'ru'));
  const claims = new Map();
  // A rank-0 and a rank-10 mod share an asset ID but are not interchangeable.
  const ranks = new Map();
  for (const item of data.build?.items || []) {
    if (item.kind!=='mod' || !item.stacks) continue;
    const pool=new Map();
    for (const s of item.stacks) pool.set(s.rank,(pool.get(s.rank)||0)+s.quantity);
    ranks.set(item.id,pool);
  }
  const expired=row=>row.stale || (row.expires!=null && row.expires<=Date.now()/1000);
  const warnings = [...data.warnings];
  const finance = data.finance;
  const budget = count(prefs.budget) && count(data.buyCommitment) ? Math.max(0,prefs.budget-data.buyCommitment) : null;
  let left = budget;
  const spenders = new Set();
  const masteries = data.items.filter(i=>i.masteryable).map(i=>({
    id:i.id,name:label(i),search:search(i),mastered:i.mastered
  })).sort((a,b)=>a.name.localeCompare(b.name,'ru'));
  const masteryId = prefs.masteryId || masteries.find(i=>i.mastered===false)?.id ||
    masteries.find(i=>i.mastered==null)?.id || masteries[0]?.id || '';
  if (finance.unknown) warnings.push('Есть обмены с неизвестной суммой. Показана только подтверждённая часть.');
  if (count(prefs.budget) && data.buyCommitment == null) warnings.push('Сумма открытых ордеров на покупку неизвестна. Бюджет не распределён.');
  if (data.buyCommitment > 0) warnings.push('В ордерах на покупку занято '+amount(data.buyCommitment)+' пл.');
  function goal(id) {
    const g = {id,title:titles[id],paused:id==='money' && earned?finance.paused:!!prefs.paused[id],
      done:null,total:null,unit:'',summary:'',actions:[]};
    function add(kind,title,detail,item,link=null,alternative=false) {
      const links=(Array.isArray(link)?link:[link]).filter(Boolean);
      g.actions.push({kind,title,detail,search:search(item),links,alternative});
    }
    function conflict(item) {
      const owners = [...(claims.get(item.id) || [])].filter(owner=>owner!==id);
      if (!owners.length) return false;
      add('conflict',label(item)+' · пересечение целей',
        'Свободные копии уже в плане «'+owners.map(owner=>titles[owner]).join('», «')+'». Подними эту цель выше для перераспределения.',item);
      return true;
    }
    function take(item,n=1) {
      const available = stock.get(item.id);
      if (!count(available)) return null;
      const used = Math.min(available,n);
      if (used) {
        stock.set(item.id,available-used);
        if (!claims.has(item.id)) claims.set(item.id,new Set());
        claims.get(item.id).add(id);
      }
      return used;
    }
    function routes(item,n,quote=item) {
      const name = label(item);
      if (id==='build' && (item.listed || item.reserved || item.equipped))
        add('info','Занято · '+name,[
          item.listed && 'На продаже '+item.listed,item.reserved && 'В резерве '+item.reserved,
          item.equipped && 'Экипировано '+item.equipped
        ].filter(Boolean).join(' · '),item);
      for (const relic of (item.relics || []).slice(0,2)) add('relic','Вскрыть реликвию · '+name,relic,item,farm(item,'relic'));
      for (const source of (item.sources || []).slice(0,2)) add('farm','Добыть · '+name,source,item,farm(item));
      for (const path of (item.conditional || []).slice(0,2))
        add('info','Проверить условия · '+name,path.detail,item,farm(item,path.mode),true);
      const cost = quote.price * n;
      if (expired(quote)) add('buy','Цена устарела · '+name,'Обнови цену в разделе рынка. В бюджет она не включена.',item,market(item,quote.rank) || farm(item,'buy'),true);
      else if (count(quote.price) && cost>0 && Number.isSafeInteger(cost)) {
        let detail = n+' шт. × '+quote.price+' пл. по свежей цене WFM. ';
        if (count(quote.rank)) detail+='Ранг '+quote.rank+'. ';
        if (left===null) detail+='Доступный бюджет неизвестен.';
        else if (cost<=left) {
          left-=cost;
          spenders.add(id);
          detail+='В плане '+cost+' пл. Остаток '+left+' пл.';
        } else {
          const prior=[...spenders].filter(k=>k!==id);
          const blocked=prior.length && cost<=budget;
          add(blocked?'conflict':'buy','Купить · '+name,detail+'Не хватает '+(cost-left)+' пл.'+
            (blocked?' Подними цель выше «'+titles[prior[0]]+'».':''),item,market(item,quote.rank) || farm(item,'buy'),true);
          return;
        }
        add('buy','Купить · '+name,detail,item,market(item,quote.rank) || farm(item,'buy'));
      } else if (!item.sources?.length && !item.relics?.length && !item.conditional?.length)
        add('info',name+' · нужно '+n,'Цена и маршрут неизвестны. Проверь источники предмета.',item,farm(item),true);
    }
    function craft(item,n=1) {
      const result = planCrafts(data.items.map(i=>({...i,quantity:stock.get(i.id)})),[{id:item.id,quantity:n}]);
      const root = result.roots[0];
      if (!root?.children.length) { routes(item,n); return; }
      const ready = !result.issues.length && !result.missing.length;
      add('craft',(ready?'Скрафтить · ':'Подготовить сборку · ')+label(item),
        [ready?'Компоненты есть. Проверь кузницу.':'Сначала собери недостающие компоненты.',
          count(result.credits)?amount(result.credits)+' кр.':'Стоимость неизвестна',
          count(result.seconds)?Math.ceil(result.seconds/60)+' мин.':'Время неизвестно'].join(' · '),item,recipe(item),!ready);
      function visit(node) {
        const part = items.get(node.id);
        if (!part) { add('info',node.name,'Остаток неизвестен. Проверь каталог.',node); return; }
        if (node.used) take(part,node.used);
        if (node.used !== null && node.used < node.required) {
          conflict(part);
          if (part.reserved || part.listed || part.equipped)
            add('info','Ограничения · '+label(part),part.reason || 'Часть запаса занята ордерами или резервами.',part);
        }
        if (node.used===null) add('info',label(part),'Доступное количество неизвестно. Проверь синхронизацию и ордера.',part);
        if (node.batches>0) add('craft','Скрафтить · '+label(part),'Нужно изготовить партий — '+node.batches+'.',part,recipe(part),true);
        node.children.forEach(visit);
      }
      root.children.forEach(visit);
      for (const missing of result.missing) {
        if (missing.missing>0 && items.has(missing.id)) routes(items.get(missing.id),missing.missing);
      }
      if (result.issues.length) add('info','Неполный расчёт','Не все остатки или рецепты известны. Проверь коллекцию.');
      return root;
    }
    function money() {
      if (!earned) {
        const value=data.verified ? data.balances?.[currency] : null;
        const done=count(value)?value:null;
        const unit=currency==='credits'?'кр.':'эндо';
        const summary=done===null?'Баланс неизвестен. Обнови снимок игры.':
          done>=limit?'Нужная сумма в наличии.':'Осталось '+amount(limit-done)+' '+unit;
        Object.assign(g,{done,total:limit,unit,summary});
        add('info','Баланс по игровому снимку',summary,null,section('items','Открыть инвентарь'));
        return;
      }
      if (finance.createdAt===null) {
        Object.assign(g,{notStarted:true,done:0,total:limit,unit:'пл.',summary:'Цель ещё не начата. Прошлые обмены в прогресс не войдут.'});
        add('info','Начать цель','После старта учитываются только подтверждённые доходы и расходы.');
        return;
      }
      const net=finance.revenue-finance.expenses;
      Object.assign(g,{done:net,total:limit,unit:'пл.',summary:'Получено '+finance.revenue+' пл. · Потрачено '+finance.expenses+' пл.'});
      if (net>=limit) { add('info','Цель выполнена','Подтверждённый итог достиг '+amount(limit)+' пл.',null,section('deals','Посмотреть сделки')); return; }
      let gap=limit-net;
      for (const row of data.sales) {
        if (row.parts) {
          if (!data.verified || expired(row) || !count(row.price) || !row.price || !row.parts.length) continue;
          const parts=row.parts.map(p=>({item:items.get(p.id),qty:p.quantity}));
          const short=parts.filter(({item,qty})=>!item || !count(qty) || !qty ||
            !count(stock.get(item.id)) || stock.get(item.id)<qty);
          if (short.length) {
            for (const {item} of short) if (item) conflict(item);
            continue; // Never debit even one part of a plan that cannot be completed.
          }
          for (const {item,qty} of parts) take(item,qty);
          const scope=row.choice==='set'?'Продать комплект · ':'Продать по частям · ';
          const detail=parts.map(({item,qty})=>label(item)+' × '+qty).join('; ');
          add('sell',scope+label(row),detail+'. Возможная выручка '+row.price+' пл.',row, row.choice==='set' ? market(row) : row.parts.map(part=>{
            const link=inventory(part); return link && {...link,label:label(part)};
          }));
          gap-=row.price;
          if (gap<=0) break;
          continue;
        }
        const item=items.get(row.id);
        if (!item || !data.verified || !count(row.quantity) || !row.quantity) continue;
        if (expired(row) || !count(row.price) || !row.price) {
          add('info',label(item),expired(row)?'Цена устарела. Обнови её в инвентаре.':'Цена неизвестна.',item);
          continue;
        }
        const pool=ranks.get(item.id);
        const limit=pool ? pool.get(row.rank) || 0 : row.quantity;
        const n=take(item,Math.min(limit,row.quantity,Math.ceil(gap/row.price)));
        if (!n) { conflict(item); continue; }
        if (pool) pool.set(row.rank,limit-n);
        gap-=n*row.price;
        add('sell','Продать · '+label(item)+(count(row.rank)?' · ранг '+row.rank:''),n+' шт. × '+row.price+' пл. по свежей цене WFM. Возможная выручка '+(n*row.price)+' пл.',item,inventory(row));
        if (gap<=0) break;
      }
      if (!g.actions.some(a=>a.kind==='sell')) add('info','Проверить свободные копии','Нет подтверждённых предложений. Проверь остатки, ордера и цены в инвентаре.',null,section('items','Открыть инвентарь'));
      add('info','Что уже засчитано','Суммы меняются после подтверждённого обмена. Рынок и выставленные ордера в итог не входят.',null,section('deals','Открыть журнал сделок'),true);
      g.actions.push(sessionAction(data.hourly));
    }
    function target(item,mastery) {
      g.total=mastery?1:quantity;
      if (!item || item.choiceOnly) {
        g.summary=mastery?'Выбери снаряжение из коллекции.':'Выбери предмет или ресурс из локального каталога.';
        add('info','Проверить коллекцию','Нужны локальные данные предмета и синхронизированный инвентарь.',null,section('collection','Открыть коллекцию'));
        return;
      }
      if (mastery) {
        g.summary=label(item)+(item.manual?' · ручная отметка':'');
        g.done=item.mastered==null?null:Number(item.mastered);
        if (g.done===1) { add('info','Мастерство подтверждено','Выбери другой предмет для прокачки.',item,masteryLink(item)); return; }
        if (g.done===null) add('info','Мастерство неизвестно','Проверь данные опыта. Владение не подтверждает освоение.',item,masteryLink(item));
      }
      if (!mastery && (quantity>1 || !item.recipe)) {
        const have=take(item,quantity);
        Object.assign(g,{done:have,unit:'шт.',summary:have===null?'Свободный остаток неизвестен.':
          have===quantity?'Нужное количество в наличии.':'Не хватает '+amount(quantity-have)+' шт.'});
        if (have===null) add('info','Проверить остатки',g.summary,item,section('items','Открыть инвентарь'));
        else if (have===quantity) add('info','Цель выполнена',g.summary,item,section('items','Открыть инвентарь'));
        else {
          conflict(item);
          if(item.recipe) craft(item,quantity-have);
          else routes(item,quantity-have);
        }
        return;
      }
      const owned=take(item);
      if (owned===1 && !mastery) {
        g.done=1;
        g.summary=label(item)+' в инвентаре.';
        add('info','Сборка подтверждена',g.summary,item,masteryLink(item));
        return;
      }
      if (owned===null) {
        for (const source of (item.sources || []).slice(0,2)) add('farm','Добыть · '+label(item),source,item,farm(item),true);
        add('info','Обновить инвентарь','Наличие предмета неизвестно. Проверь снимок и ордера.',item,section('items','Открыть инвентарь'));
        if (!mastery) g.summary='Сборка не подтверждена.';
      } else if (!owned) {
        conflict(item);
        const root=craft(item);
        if (!mastery) {
          const parts=root?.children || [];
          g.total=parts.length+1;
          g.done=parts.some(p=>p.used===null)?null:parts.filter(p=>p.used>=p.required).length;
          g.unit='этапов';
          g.summary='Компоненты и финальная сборка. Готовый предмет пока не подтверждён.';
        }
      }
      if (mastery && owned===1) add('farm','Прокачать · '+label(item),'Экипируй предмет, набери опыт и синхронизируй коллекцию для проверки мастерства.',item,masteryLink(item));
    }
    function loadout() {
      if (!build) {
        g.summary='Выбери сохранённый билд.';
        add('info','Сохранить билд','Открой раздел «Билды» и сохрани снаряжение со слотами.',null,buildLink(prefs.buildId));
        return;
      }
      const source=structuredClone(data.build || {items:[]});
      for (const item of source.items) {
        const pool=ranks.get(item.id);
        if (pool) item.stacks=Array.from(pool,([rank,quantity])=>({rank,quantity}));
      }
      const resolved=resolveBuildIds(structuredClone(build),indexIds(source.items));
      const report=evaluate(resolved,source);
      g.summary=build.name;
      g.total=0; g.done=0; g.unit='позиций';
      function slot(id,row,rank) {
        if (!id) return;
        g.total++;
        const item=items.get(id);
        if (!data.verified || !item || row.status==='unknown' || !count(stock.get(id))) {
          add('info',label(item),'Ранг или доступный остаток неизвестен. Обнови инвентарь.',item,section('items','Открыть инвентарь'));
          g.done=null;
        } else if (row.status!=='missing' && take(item)) {
          const pool=ranks.get(id);
          const usedRank=row.status==='ready'?rank:row.ownedRank;
          if (pool) pool.set(usedRank,pool.get(usedRank)-1);
          if (row.status==='ready') { if (g.done!==null) g.done++; }
          else add('craft','Улучшить · '+label(item),row.endo==null?'Стоимость улучшения неизвестна.':
            amount(row.endo)+' эндо · '+amount(row.credits)+' кр.',item,buildLink(prefs.buildId));
        } else {
          conflict(item);
          if (item.recipe) craft(item);
          else routes(item,1,{price:row.platinum,stale:row.stale,rank:row.purchaseRank});
        }
      }
      resolved.equipment.forEach((gear,i)=>{
        const info=report.equipment[i];
        slot(gear.id,info);
        gear.slots.forEach((s,j)=>slot(s.id,info.slots[j],s.rank));
        if (info.forma>0) add('info','Проверить полярности','Для размещения модов потребуется форм — '+info.forma+'.',null,buildLink(prefs.buildId));
        if (info.forma===null && gear.slots.some(s=>s.id)) add('info','Проверить вместимость','Совместимость по ёмкости не подтверждена.',null,buildLink(prefs.buildId));
      });
      if (g.total>0 && g.done===g.total) add('info','Все позиции в наличии','Снаряжение и ранги подтверждены. Проверь установку в арсенале.',null,buildLink(prefs.buildId));
      if (!g.total) add('info','Добавить снаряжение','В сохранённом билде нет позиций для проверки.',null,buildLink(prefs.buildId));
    }
    if (!g.paused) {
      if (id==='money') money();
      if (id==='build') loadout();
      if (id==='wisp') target(picked,false);
      if (id==='mastery') target(items.get(masteryId),true);
    } else {
      Object.assign(g,prefs.paused[id] || {});
      if (id==='money' && earned) Object.assign(g,{done:finance.revenue-finance.expenses,total:limit,unit:'пл.'});
      g.summary='На паузе · ресурсы свободны';
      add('info','Продолжить цель','После возобновления план будет пересчитан по текущим данным.');
    }
    return g;
  }
  return {goals:prefs.order.map(goal),warnings,masteryId,masteries,budget:prefs.budget,targetId,choices,quantity,currency,amount:limit};
}
