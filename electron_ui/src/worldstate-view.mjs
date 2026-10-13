// Pure, testable presentation helpers. Times are verified UTC expiry seconds.
export const mainCycleNames = [
  {key:'earth',name:'Земля'}, {key:'cetus',name:'Цетус'},
  {key:'vallis',name:'Долина Сфер'}, {key:'cambion',name:'Камбионский дрейф'}
];

export function isFreshCycle(cycle, now) {
  return Boolean(cycle && cycle.state && cycle.state !== 'Нет данных' &&
    Number.isFinite(Number(cycle.expiry)) && Number(cycle.expiry)>now);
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
