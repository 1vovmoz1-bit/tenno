'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const {PythonEngine}=require('./backend.cjs');

test('4205 heavy mod records survive the real framed Python→Node transport and explicit detail fetch',async t=>{
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'tenno-page-'));
  t.after(()=>fs.rm(root,{force:true,recursive:true,maxRetries:5,retryDelay:100}));
  // Use the real Engine.dispatch, main loop, ASCII serializer and Node reader;
  // substitute ONLY data and network/background startup. No user snapshot.
  const source=path.resolve(__dirname,'..','..');
  await fs.writeFile(path.join(root,'electron_bridge.py'),`import sys
sys.path.insert(0,${JSON.stringify(source)})
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import electron_bridge as b
from test_inventory_paging import fixture
e=fixture(4205)
e.start_public_cache=lambda:None
e.pool=ThreadPoolExecutor(max_workers=1)
e.shutdown=lambda:e.pool.shutdown()
e.price_cache=SimpleNamespace(get=lambda *a,**k: True)
b.Engine=lambda:e
b.log_world_start=lambda version:None
b.main()
`);
  const bridge=new PythonEngine({root,python:process.env.TENNO_PYTHON||'python3'});
  const events=[];
  bridge.on('event',evt=>events.push(evt));
  bridge.start();
  // Wait for the owned child to close before deleting its working directory.
  // Windows locks a process cwd until it exits; stop() initiates async shutdown.
  const exited=new Promise(resolve=>bridge.proc.once('close',resolve));
  try{
    const first=await bridge.request('inventory',{},15000);
    assert.equal(first.total,4205);assert.equal(first.items.length,100);
    assert.ok(!('description' in first.items[0]));assert.ok(!('stats' in first.items[0]));
    const last=await bridge.request('inventory',{page:42},15000);
    assert.deepEqual(last.items.map(i=>i.key),Array.from({length:5},(_,i)=>'row:'+(4200+i)));
    const filtered=await bridge.request('inventory',{keyword:'SLUG_4204',sort:'buy'},15000);
    assert.deepEqual(filtered.items.map(i=>i.key),['row:4204']);
    const detail=await bridge.request('detail',{key:'row:4204'},15000);
    assert.equal(detail.description,'Ж'.repeat(240));assert.equal(typeof detail.publish_eligible,'boolean');
    await bridge.request('price_urgent',{key:detail.key},15000);
    const quote=events.find(evt=>evt.event==='price');
    assert.equal(quote.value.key,detail.key);
    assert.ok(!('stats' in quote.value) && !('description' in quote.value));
    await assert.rejects(bridge.request('inventory',{page_size:5000},15000),/параметры/);
  }finally{
    bridge.stop();
    let timer;
    try{
      await Promise.race([exited,new Promise((_,reject)=>{
        timer=setTimeout(()=>reject(new Error('Python fixture failed to close')),5000);
      })]);
    }finally{clearTimeout(timer);}
  }
});
