// A closed set of read-only destinations. A goal cannot dispatch IPC or pass a trade draft.
export const section = (route,label) => ({route,label});
export const target = (route,id,label,extra={}) => typeof id==='string' && id
  ? {route,id,label,...extra} : null;
export const recipe = item => target('collection',item?.id,'Открыть рецепт',{mode:'craft'});
export const mastery = item => target('collection',item?.id,'Карточка мастерства',{mode:'mastery'});
export const farm = (item,mode='farm') => target('routes',item?.id,
  {farm:'Где добыть',relic:'Какие реликвии',buy:'Проверить цену'}[mode],{mode});
export const market = (item,rank) => target('market',item?.marketId,'Предложения WFM',{
  name:item?.name_ru || item?.name || item?.name_en || '',
  ...(Number.isInteger(rank)&&rank>=0 ? {rank} : {})
});
export const inventory = row => target('items',row?.stockKey,'Открыть в инвентаре',{
  asset:row?.id,rank:row?.rank ?? null,charges:row?.charges ?? null
});
export const buildLink = id => id ? target('builds',id,'Открыть этот билд') : section('builds','Открыть билды');
export function canOpen(h) {
  if (!h || typeof h.label!=='string') return false;
  const id = typeof h.id==='string' && h.id.length>0 && h.id.length<=600;
  switch(h.route) {
    case 'items': return h.id===undefined || (id && typeof h.asset==='string' && h.asset.length>0);
    case 'builds': return h.id===undefined || id;
    case 'sessions': case 'deals': return h.id===undefined;
    case 'collection': return h.id===undefined || (id && ['mastery','craft'].includes(h.mode));
    case 'routes': return id && ['farm','relic','buy'].includes(h.mode);
    case 'market': return id && /^[a-zA-Z0-9_-]{1,128}$/.test(h.id);
    default: return false;
  }
}
const ref = value => String(value ?? '').toLowerCase().replace(/^\/lotus\/storeitems\//,'/lotus/');
export function sameStack(h,row) {
  return !!row && row.key===h.id && ref(row.game_ref)===ref(h.asset) &&
    (row.rank ?? null)===h.rank && (row.charges ?? null)===h.charges;
}
export function nextStep(goal) {
  if (!goal || goal.paused || goal.notStarted) return null;
  return goal.actions.find(a=>!a.alternative && a.links?.some(canOpen)) ?? null;
}
