'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const {imageUrl,imageCachePath,cachedImage,transientImage,pruneImageCache,MAX_DATABASE_CACHE_BYTES,MAX_MAIN_CACHE_BYTES}=require('./image-cache.cjs');

test('only public WFCD and WFM image key paths accepted',()=>{
  assert.equal(imageUrl('Mods/galvanized_reflex.png'),'https://cdn.warframestat.us/img/Mods/galvanized_reflex.png');
  assert.equal(imageUrl('wfm/items/images/en/something.png'),'https://warframe.market/static/assets/items/images/en/something.png');
  for(const unsafe of ['https://evil.test/img.png','../secret.png','wfm/../../image.png','wfm/x.svg','x?token=abc.png','//domain.com/x.jpg',null]){
    assert.equal(imageUrl(unsafe),null);
  }
});

test('images cached on disk and loaded offline after first fetch',async()=>{
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'tenno-img-'));
  let count=0;
  try{
    const fakeFetch=async()=>{count++;return new Response(Uint8Array.from([137,80,78,71,1,2,3]),{status:200,headers:{'content-type':'image/png'}});};
    const key='mods/test.png';
    const first=await cachedImage(root,key,{fetcher:fakeFetch});
    const second=await cachedImage(root,key,{fetcher:()=>{throw Error('No network!');}});
    assert.equal(first.cached,false);assert.equal(second.cached,true);
    assert.deepEqual(first.bytes,second.bytes);
    assert.equal(count,1);
  }finally{await fs.rm(root,{force:true,recursive:true});}
});

test('HTML and oversized remote images are not cached',async()=>{
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'tenno-img-'));
  try{
    const html=await cachedImage(root,'x.png',{fetcher:async()=>new Response('<html>x</html>',{headers:{'content-type':'text/html'}})});
    assert.equal(html,null);
    const large=await cachedImage(root,'x.jpg',{fetcher:async()=>new Response(new Uint8Array(2500001),{headers:{'content-type':'image/jpeg'}})});
    assert.equal(large,null);
    assert.deepEqual(await fs.readdir(root),[]);
  }finally{await fs.rm(root,{force:true,recursive:true});}
});

const smallPng=async()=>new Response(Uint8Array.from([137,80,78,71,1,2,3]),{status:200,headers:{'content-type':'image/png'}});
const inTemp=async action=>{
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'tenno-img-limit-'));
  try{await action(root);}finally{await fs.rm(root,{force:true,recursive:true});}
};

test('independent image-cache limits match the configured disk budget',()=>{
  assert.equal(MAX_DATABASE_CACHE_BYTES,50*1024*1024);
  assert.equal(MAX_MAIN_CACHE_BYTES,300*1024*1024);
});

test('prunes legacy cached images by last use without deleting unrelated files',()=>inTemp(async root=>{
  await fs.writeFile(path.join(root,'other.txt'),'keep');
  for(let i=0;i<3;i++){
    const filename=imageCachePath(root,`item${i}.png`);
    await fs.writeFile(filename,Buffer.alloc(7));
    const age=new Date(Date.now()-(3-i)*3600_000);
    await fs.utimes(filename,age,age);
  }
  const result=await pruneImageCache(root,14);
  assert.equal(result.bytes,14);
  assert.equal(result.files,2);
  await assert.rejects(fs.stat(imageCachePath(root,'item0.png')),{code:'ENOENT'});
  assert.equal(await fs.readFile(path.join(root,'other.txt'),'utf8'),'keep');
}));

test('reading an image keeps it newer than an unused image during eviction',()=>inTemp(async root=>{
  await cachedImage(root,'a.png',{fetcher:smallPng,maxBytes:14});
  await new Promise(resolve=>setTimeout(resolve,15));
  await cachedImage(root,'b.png',{fetcher:smallPng,maxBytes:14});
  await new Promise(resolve=>setTimeout(resolve,15));
  await cachedImage(root,'a.png',{fetcher:()=>{throw Error('offline');},maxBytes:14});
  await new Promise(resolve=>setTimeout(resolve,15));
  await cachedImage(root,'c.png',{fetcher:smallPng,maxBytes:14});
  assert.equal((await pruneImageCache(root,14)).bytes,14);
  assert.equal((await cachedImage(root,'a.png',{fetcher:()=>{throw Error('offline');},maxBytes:14})).cached,true);
  await assert.rejects(fs.stat(imageCachePath(root,'b.png')),{code:'ENOENT'});
}));

test('parallel downloads respect the per-directory cache limit',()=>inTemp(async root=>{
  await Promise.all(Array.from({length:24},(_,i)=>cachedImage(root,`pic${i}.png`,{fetcher:smallPng,maxBytes:28})));
  const result=await pruneImageCache(root,28);
  assert.ok(result.bytes<=28);
  assert.ok(result.files<=4);
}));

test('reference cache eviction never deletes a main-cache file',()=>inTemp(async base=>{
  const main=path.join(base,'item-images'),database=path.join(base,'database-images');
  await cachedImage(main,'same.png',{fetcher:smallPng,maxBytes:7});
  await cachedImage(database,'same.png',{fetcher:smallPng,maxBytes:7});
  await cachedImage(database,'second.png',{fetcher:smallPng,maxBytes:7});
  assert.equal((await cachedImage(main,'same.png',{fetcher:()=>{throw Error('offline');}})).cached,true);
  assert.equal((await pruneImageCache(database,7)).bytes,7);
}));

test('inventory images are transient and never written to disk',async()=>{
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'tenno-transient-'));
  const calls=[];
  const fetcher=async(url,options)=>{
    calls.push({url,options});
    return new Response(Uint8Array.from([137,80,78,71,1,2,3]),{
      status:200,headers:{'content-type':'image/png'}
    });
  };
  try{
    const first=await transientImage('Resources/sample.png',{fetcher});
    const second=await transientImage('Resources/sample.png',{fetcher});
    assert.equal(first.cached,false);
    assert.deepEqual(first.bytes,second.bytes);
    assert.equal(calls.length,2);
    assert.equal(calls[0].options.cache,'no-store');
    assert.equal(calls[0].options.headers['Cache-Control'],'no-store');
    assert.deepEqual(await fs.readdir(root),[]);
    assert.equal(await transientImage('../secret.png',{fetcher}),null);
    assert.equal(calls.length,2);
  }finally{await fs.rm(root,{recursive:true,force:true});}
});

test('protocol gate bounds active image buffers and skips cancelled queued requests',async()=>{
  const {makeImageRequestGate,MAX_IMAGE_INFLIGHT}=require('./image-cache.cjs');
  const gate=makeImageRequestGate(), releases=[];
  let active=0,peak=0,calls=0;
  function work(){calls++;active++;peak=Math.max(peak,active);
    return new Promise(resolve=>releases.push(()=>{active--;resolve();}));
  }
  const first=Array.from({length:MAX_IMAGE_INFLIGHT},()=>gate(work));
  const controller=new AbortController();
  const aborted=gate(work,controller.signal);
  const after=gate(work);
  controller.abort();
  await assert.rejects(aborted,{name:'AbortError'});
  await Promise.resolve();
  assert.equal(peak,MAX_IMAGE_INFLIGHT);
  assert.equal(calls,MAX_IMAGE_INFLIGHT);
  releases.shift()();
  await first[0];
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(calls,MAX_IMAGE_INFLIGHT+1);
  assert.equal(peak,MAX_IMAGE_INFLIGHT);
  for(const release of releases)release();
  await Promise.all([...first,after]);
  await assert.rejects(gate(()=>{throw Error('fixture failure');}),/fixture failure/);
  assert.equal(await gate(()=>42),42);
});

test('aborted image request neither reads a file nor begins a remote fetch',async()=>{
  const controller=new AbortController();controller.abort();
  const fetcher=()=>{throw Error('must not fetch');};
  await assert.rejects(transientImage('test.png',{fetcher,signal:controller.signal}),{name:'AbortError'});
  await assert.rejects(cachedImage('unused','test.png',{fetcher,signal:controller.signal}),{name:'AbortError'});
});
