export function sourceType(url){
  if(typeof url!=='string' || url.length>65536 || !/^https:\/\//.test(url) || /[\s\\]/.test(url))return '';
  try{
    const u=new URL(url);
    if(u.port||u.username||u.password)return '';
    const host=u.hostname.replace(/^www\./,'');
    if(host==='alan.games' && !u.search && /^\/builder\/?$/.test(u.pathname) && /^#b=[jz][A-Za-z0-9_-]+$/.test(u.hash))return 'Alan.Games';
    if(host==='arsenyx.com' && (!u.search || /^\?v=\d{1,3}$/.test(u.search)) && /^\/builds\/[-A-Za-z0-9_]{1,100}\/?$/.test(u.pathname) && !u.hash)return 'Arsenyx';
    if(host==='overframe.gg' && !u.search && /^\/build\/\d+(?:\/[-a-zA-Z0-9_%]+){0,2}\/?$/.test(u.pathname) && !u.hash)return 'Overframe';
  }catch{}
  return '';
}
export function validSource(source){
  if(!source || typeof source!=='object' || !sourceType(source.url))return false;
  const shards=source.shards;
  if(Object.hasOwn(source,'shards') && (sourceType(source.url)!=='Arsenyx'||!shards||
    Object.keys(shards).length!==2||typeof shards.id!=='string'||!shards.id.startsWith('/Lotus/')||shards.id.length>600||
    !Array.isArray(shards.terms)||shards.terms.length>5||!shards.terms.every(t=>t &&
      Object.keys(t).length===2 && ['strength','duration'].includes(t.key) && [10,15].includes(t.value))))return false;
  return Object.keys(source).length===(shards?3:2) &&
    Array.isArray(source.notes) && source.notes.length<=80 &&
    source.notes.every(line=>typeof line==='string' && line.length<=4096 && !/[\x00-\x1f]/.test(line));
}
