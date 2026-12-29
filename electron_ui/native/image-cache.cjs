'use strict';
/** Allowlisted, on-demand disk cache for public WFCD/WFM images. */
const fs = require('node:fs/promises');
const path = require('node:path');
const {createHash,randomUUID} = require('node:crypto');

const MAX_IMAGE_BYTES=2_500_000;
const MAX_IMAGE_INFLIGHT=6;
const MAX_MAIN_CACHE_BYTES=300*1024*1024;
const MAX_DATABASE_CACHE_BYTES=50*1024*1024;
const HASHED_IMAGE=/^[a-f0-9]{64}\.(?:png|jpe?g|webp)$/i;
const states=new Map();
const EXTENSIONS=/\.(?:png|jpe?g|webp)$/i;
function imageUrl(key){
  if(typeof key!=='string' || !key || key.length>220 || key.startsWith('/') || key.includes('\\') ||
    key.includes('..') || key.includes(':') || key.includes('?') || key.includes('#') ||
    !/^[a-zA-Z0-9_/.-]+$/.test(key) || !EXTENSIONS.test(key))return null;
  const isMarket=key.startsWith('wfm/');
  const name=isMarket?key.slice(4):key;
  if(!name || name.split('/').some(part=>!part || part==='.' || part==='..'))return null;
  const host=isMarket?'https://warframe.market/static/assets/':'https://cdn.warframestat.us/img/';
  return host + name.split('/').map(encodeURIComponent).join('/');
}
function imageType(key){
  return /\.webp$/i.test(key)?'image/webp':/\.jpe?g$/i.test(key)?'image/jpeg':'image/png';
}
function imageCachePath(root,key){
  return path.join(root,createHash('sha256').update(key).digest('hex') + path.extname(key).toLowerCase());
}

function stateFor(root){
  if(!states.has(root))states.set(root,{files:null,total:0,queue:Promise.resolve()});
  return states.get(root);
}
function withCacheLock(root,fn){
  const state=stateFor(root);
  const pending=state.queue.then(()=>fn(state));
  state.queue=pending.catch(()=>{});
  return pending;
}
async function loadIndex(root,state){
  if(state.files)return;
  const files=new Map();let total=0;
  let entries;
  try{entries=await fs.readdir(root,{withFileTypes:true});}
  catch(error){if(error.code==='ENOENT'){state.files=files;state.total=0;return;}throw error;}
  const matching=entries.filter(entry=>entry.isFile()&&HASHED_IMAGE.test(entry.name));
  // Bound stat concurrency; a large old cache must not create thousands of requests at once.
  for(let i=0;i<matching.length;i+=48){
    const details=await Promise.all(matching.slice(i,i+48).map(async entry=>{
      try{const stat=await fs.stat(path.join(root,entry.name));return {name:entry.name,size:stat.size,used:stat.mtimeMs};}
      catch{return null;}
    }));
    for(const item of details){if(item){files.set(item.name,{size:item.size,used:item.used});total+=item.size;}}
  }
  state.files=files;state.total=total;
}
async function trimCache(root,state,maxBytes){
  if(state.total<=maxBytes)return;
  const oldest=[...state.files].sort((a,b)=>a[1].used-b[1].used || a[0].localeCompare(b[0]));
  for(const [name,item] of oldest){
    if(state.total<=maxBytes)break;
    await fs.rm(path.join(root,name),{force:true});
    state.files.delete(name);
    state.total-=item.size;
  }
}
function cacheLimit(maxBytes){
  if(!Number.isSafeInteger(maxBytes)||maxBytes<=0)throw new RangeError('Invalid image cache limit');
  return maxBytes;
}
async function pruneImageCache(root,maxBytes=MAX_MAIN_CACHE_BYTES){
  cacheLimit(maxBytes);
  return withCacheLock(root,async state=>{
    await loadIndex(root,state);
    await trimCache(root,state,maxBytes);
    return {bytes:state.total,files:state.files.size};
  });
}

// Shared guarded image fetch; transient inventory images must never reach the disk cache.
// The custom protocol can receive many requests at once (100 inventory tiles
// and multiple windows). Bound compressed buffers across both disk/network and
// skip requests Chromium has cancelled, without retaining any image bytes.
function makeImageRequestGate(limit=MAX_IMAGE_INFLIGHT){
  if(!Number.isSafeInteger(limit)||limit<1)throw new RangeError('Invalid image concurrency');
  let active=0;
  const waiting=[];
  function drain(){
    while(active<limit&&waiting.length){
      const job=waiting.shift();
      job.signal?.removeEventListener('abort',job.abort);
      if(job.signal?.aborted){job.reject(job.signal.reason);continue;}
      active++;
      Promise.resolve().then(()=>{
        job.signal?.throwIfAborted();
        return job.work();
      }).then(job.resolve,job.reject).finally(()=>{active--;drain();});
    }
  }
  return (work,signal)=>new Promise((resolve,reject)=>{
    if(signal?.aborted){reject(signal.reason);return;}
    const job={work,signal,resolve,reject,abort:()=>{
      const index=waiting.indexOf(job);
      if(index!==-1){waiting.splice(index,1);reject(signal.reason);}
    }};
    signal?.addEventListener('abort',job.abort,{once:true});
    waiting.push(job);drain();
  });
}

async function fetchImage(key,{fetcher=globalThis.fetch,transient=false,signal}={}){
  const url=imageUrl(key);
  if(!url)return null;
  signal?.throwIfAborted();
  const timeout=AbortSignal.timeout(15000);
  const options={signal:signal?AbortSignal.any([signal,timeout]):timeout};
  if(transient){
    options.cache='no-store';
    options.headers={'Cache-Control':'no-store'};
  }
  const response=await fetcher(url,options);
  if(!response?.ok)return null;
  const header=String(response.headers?.get?.('content-type')||'').toLowerCase();
  if(header && !header.startsWith('image/'))return null;
  const expected=Number(response.headers?.get?.('content-length')||0);
  if(expected>MAX_IMAGE_BYTES)return null;
  // Abort reading oversized bodies, including chunked responses without size.
  let bytes;
  if(response.body?.getReader){
    const reader=response.body.getReader();
    const parts=[];let total=0;
    try{
      while(true){
        const {done,value}=await reader.read();
        if(done)break;
        total+=value.byteLength;
        if(total>MAX_IMAGE_BYTES){await reader.cancel();return null;}
        parts.push(Buffer.from(value));
      }
    }finally{reader.releaseLock();}
    bytes=Buffer.concat(parts,total);
  }else{
    bytes=Buffer.from(await response.arrayBuffer());
  }
  if(!bytes.length || bytes.length>MAX_IMAGE_BYTES)return null;
  return {bytes,type:imageType(key),cached:false};
}

async function transientImage(key,{fetcher=globalThis.fetch,signal}={}){
  return fetchImage(key,{fetcher,transient:true,signal});
}

async function cachedImage(root,key,{fetcher=globalThis.fetch,maxBytes=MAX_MAIN_CACHE_BYTES,signal}={}){
  const url=imageUrl(key);
  if(!url)return null;
  cacheLimit(maxBytes);
  const filename=imageCachePath(root,key);
  signal?.throwIfAborted();
  try{
    const stat=await fs.stat(filename);
    if(stat.isFile() && stat.size>0 && stat.size<=MAX_IMAGE_BYTES){
      const bytes=await fs.readFile(filename,signal?{signal}:undefined);
      const used=new Date();
      await fs.utimes(filename,used,used).catch(()=>{});
      const item=states.get(root)?.files?.get(path.basename(filename));
      if(item)item.used=used.getTime();
      return {bytes,type:imageType(key),cached:true};
    }
  }catch{}
  signal?.throwIfAborted();
  const downloaded=await fetchImage(key,{fetcher,signal});
  if(!downloaded)return null;
  const {bytes}=downloaded;
  await withCacheLock(root,async state=>{
    signal?.throwIfAborted();
    await loadIndex(root,state);
    await fs.mkdir(root,{recursive:true});
    const tmp=filename+'.'+randomUUID()+'.tmp';
    try{await fs.writeFile(tmp,bytes);await fs.rename(tmp,filename);}
    finally{await fs.rm(tmp,{force:true}).catch(()=>{});}
    const name=path.basename(filename);
    const existing=state.files.get(name);
    state.total+=bytes.length-(existing?.size||0);
    state.files.set(name,{size:bytes.length,used:Date.now()});
    await trimCache(root,state,maxBytes);
  });
  return {bytes,type:imageType(key),cached:false};
}
module.exports={MAX_IMAGE_BYTES,MAX_IMAGE_INFLIGHT,makeImageRequestGate,MAX_MAIN_CACHE_BYTES,MAX_DATABASE_CACHE_BYTES,imageUrl,imageType,imageCachePath,pruneImageCache,cachedImage,transientImage};
