'use strict';
/** Allowlisted, on-demand disk cache for public WFCD/WFM images. */
const fs = require('node:fs/promises');
const path = require('node:path');
const {createHash,randomUUID} = require('node:crypto');

const MAX_IMAGE_BYTES=2_500_000;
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
async function fetchImage(key,{fetcher=globalThis.fetch,transient=false}={}){
  const url=imageUrl(key);
  if(!url)return null;
  const options={signal:AbortSignal.timeout(15000)};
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

// Inventory thumbnails are served from the CDN without writing to local storage.
async function transientImage(key,{fetcher=globalThis.fetch}={}){
  return fetchImage(key,{fetcher,transient:true});
}

async function cachedImage(root,key,{fetcher=globalThis.fetch}={}){
  const url=imageUrl(key);
  if(!url)return null;
  const filename=imageCachePath(root,key);
  try{
    const stat=await fs.stat(filename);
    if(stat.isFile() && stat.size>0 && stat.size<=MAX_IMAGE_BYTES)return {bytes:await fs.readFile(filename),type:imageType(key),cached:true};
  }catch{}
  const downloaded=await fetchImage(key,{fetcher});
  if(!downloaded)return null;
  const {bytes}=downloaded;
  await fs.mkdir(root,{recursive:true});
  const tmp=filename+'.'+randomUUID()+'.tmp';
  try{await fs.writeFile(tmp,bytes);await fs.rename(tmp,filename);}
  finally{await fs.rm(tmp,{force:true}).catch(()=>{});}
  return {bytes,type:imageType(key),cached:false};
}
module.exports={MAX_IMAGE_BYTES,imageUrl,imageType,imageCachePath,cachedImage,transientImage};
