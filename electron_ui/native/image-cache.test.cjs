'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const {imageUrl,cachedImage,transientImage}=require('./image-cache.cjs');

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
