function read(key, fallback) {
  try { return JSON.parse(window.localStorage.getItem(key)) ?? fallback; }
  catch { return fallback; }
}
const missing = row => Number.isSafeInteger(row?.owned) && row.owned >= 0 && row.owned < row.need;
function unmastered(row, marks) {
  return missing(row) && row.equipment && row.built === false &&
    (marks.get(row.equipment) ?? row.mastery) === 'unmastered';
}
function manualMarks() {
  try { return new Map(read('tenno.collection.mastery.v1.desktop', [])); }
  catch { return new Map(); }
}
export function masteryTargets(context, marks=manualMarks()) {
  return Object.keys(context ?? {}).filter(id=>unmastered(context[id], marks));
}
export function reason(slug, row, goals, wishes, marks) {
  if (Array.isArray(goals?.order)) {
    for (const id of goals.order) {
      if (goals.paused?.[id]) continue;
      if (id==='wisp' && goals.targetId) {
        const target=goals.targetId.toLowerCase().replace('/lotus/storeitems/','/lotus/');
        if (row?.ref===target && Number.isSafeInteger(row.owned) && row.owned<(goals.quantity??1)) return 'Цель';
        if (missing(row) && row.built===false && row.equipment?.toLowerCase()===target) return 'Цель';
      }
      if (!missing(row) || row.built!==false) continue;
      if (id==='wisp' && !goals.targetId && row.group==='wisp_prime_set') return 'Висп';
      if (id==='mastery' && goals.masteryId===row.equipment && unmastered(row,marks)) return 'Мастерство';
    }
  }
  return Array.isArray(wishes) && wishes.includes(slug) ? 'Нужна' : '';
}

// Read only the current opening. Never persist stock, infer a pickup or block OCR.
export async function annotateRewards(api, opening, matches) {
  const reward_slugs=matches.filter(m=>m?.slug && !m.problem).map(m=>m.slug);
  if (!reward_slugs.length || !api?.relicAdvice) return;
  const goals=read('tenno.goals.v1',null), wishes=read('tenno.relic.wanted.v1',[]), marks=manualMarks();
  let context={};
  try {
    const reply=await api.call('relic_snapshot',{reward_slugs,equipment:!!goals?.order?.length});
    if (reply?.ok && reply.data) context=reply.data;
  } catch { /* Explicit wishes remain available offline. */ }
  api.relicAdvice(opening,reward_slugs.map(slug=>{
    const row=context[slug];
    return {slug,owned:row?.owned,have:row?.have,total:row?.total,reason:reason(slug,row,goals,wishes,marks)};
  }));
}
