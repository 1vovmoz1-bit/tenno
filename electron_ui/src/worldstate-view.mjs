// Pure, testable presentation helpers. Times are verified UTC expiry seconds.
export const mainCycleNames = [
  {key:'earth',name:'Земля'}, {key:'cetus',name:'Цетус'},
  {key:'vallis',name:'Долина Сфер'}, {key:'cambion',name:'Камбионский дрейф'}
];


const fissureTierOrder = new Map([
  ['реквием',0],['requiem',0],['омния',1],['omnia',1],
  ['лит',2],['lith',2],['мезо',3],['meso',3],
  ['нео',4],['neo',4],['акси',5],['axi',5]
]);

const tierIndex = row => fissureTierOrder.get(String(row?.tier||row?.name||'').trim().toLowerCase()) ?? 6;

export function fissureAccent(row) {
  return ['requiem','omnia'][tierIndex(row)] || '';
}

// Do not reorder the state array in place: Svelte receives fresh snapshots
// each refresh, and already-known fissures can be reused during API outages.
export function sortFissures(fissures) {
  return [...(Array.isArray(fissures)?fissures:[])].sort((a,b)=>{
    const priority=tierIndex(a)-tierIndex(b);
    if(priority)return priority;
    const expiry=x=>Number.isFinite(Number(x?.expiry))&&x?.expiry!=null
      ?Number(x.expiry):Number.POSITIVE_INFINITY;
    return expiry(a)-expiry(b) ||
      String(a?.identity||'').localeCompare(String(b?.identity||''));
  });
}

// Unknown upstream isHard must not be silently labeled "ordinary".
export function fissureMode(isHard) {
  return isHard===true?'Стальной путь':isHard===false?'Обычная':'Неизвестно';
}

export function isFreshCycle(cycle, now) {
  return Boolean(cycle && cycle.state && cycle.state !== 'Нет данных' &&
    Number.isFinite(Number(cycle.expiry)) && Number(cycle.expiry)>now);
}

export function nextCycleExpiry(cycles, now) {
  const deadlines = cycles
    .filter(cycle => mainCycleNames.some(({key}) => key === cycle?.key) && isFreshCycle(cycle, now))
    .map(cycle => Number(cycle.expiry));
  return deadlines.length ? Math.min(...deadlines) : null;
}

export function cycleCountdown(expiry, now) {
  const value=Number(expiry);
  if(!Number.isFinite(value) || value<=0)return 'нет данных';
  if(value<=now)return '—';
  const remaining=Math.max(1,Math.floor(value-now));
  const days=Math.floor(remaining/86400);
  const hours=Math.floor(remaining/3600)%24;
  const minutes=Math.floor(remaining/60)%60;
  const seconds=remaining%60;
  const pad=n=>String(n).padStart(2,'0');
  if(days)return `${days} д ${hours} ч`;
  if(hours)return `${hours}:${pad(minutes)}:${pad(seconds)}`;
  if(minutes)return `${minutes} мин ${pad(seconds)} с`;
  return `${seconds} с`;
}

export function mergeWorldSnapshots(previous, incoming, now) {
  const old = previous ?? {cycles:[],fissures:[]};
  const next = incoming ?? {cycles:[],fissures:[]};
  const byKey = new Map((old.cycles ?? []).filter(e=>e?.key).map(e=>[e.key,e]));
  for (const item of next.cycles ?? []) {
    if (!item?.key) continue;
    const before=byKey.get(item.key);
    if (!before || isFreshCycle(item,now) || !isFreshCycle(before,now)) byKey.set(item.key,item);
  }
  // During an API partial outage, keep only old fissures with an unexpired
  // server-provided deadline; never fabricate a new expiry or cached event.
  const received=Array.isArray(next.fissures)?next.fissures:[];
  const freshReceived=received.filter(e=>Number.isFinite(Number(e?.expiry)) && Number(e.expiry)>now);
  const fissures=freshReceived.length ? freshReceived : (old.fissures??[])
    .filter(e=>Number.isFinite(Number(e?.expiry)) && Number(e.expiry)>now);
  return {cycles:[...byKey.values()], fissures};
}

export function worldStatus(snapshot, now) {
  const missing=mainCycleNames.filter(loc=>!isFreshCycle((snapshot?.cycles??[]).find(e=>e.key===loc.key),now));
  if (missing.length===4) return 'Нет свежих данных о циклах — проверь соединение с сервером событий';
  if (missing.length) return `Нет свежих данных: ${missing.map(e=>e.name).join(', ')}`;
  return '';
}
