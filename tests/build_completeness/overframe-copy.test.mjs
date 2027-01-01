import test from 'node:test';
import assert from 'node:assert/strict';
import {runInNewContext} from 'node:vm';
import {bookmark,readExternal} from '../../electron_ui/src/features/build-completeness/external.mjs';
import {exportBuild,readDraft} from '../../electron_ui/src/features/build-completeness/model.mjs';
import ids from '../../electron_ui/src/features/build-completeness/overframe-ids.json' with {type:'json'};
// Public Copy hrefs, read from /build/1063524/ and /build/1063822/.
const volt='https://overframe.gg/build/new/61/volt-prime/?bs=WzEsNjEsMzAsMSxbWzE5NSwzLDBdLFsxOTIsMyw0XSxbNzg5LDMsM10sWzY5NSwxMCwwXSxbODAyLDEwLDNdLFs2NDQxLDEwLDJdLFs4MDAsMTAsMV0sWzU5MjIsMTAsM10sWzMyMiw1LDNdLFs4MzksNSwzXSxbMjE2MSw1LDBdLFs1ODY2LDUsMF1dXQ==';
const saryn='https://overframe.gg/build/new/53/saryn-prime/?bs=WzEsNTMsMzAsMSxbWzE4MSwzLDRdLFs3OTMsMTAsMV0sWzY5NSwxMCwwXSxbODA2LDUsMF0sWzgwMCwxMCwxXSxbODAyLDEwLDNdLFsxNDMwLDEwLDJdLFs2Mjg0LDMsMl0sWzI5OSw1LDRdLFs4MDEsMTAsMl0sWzU4NjYsNSwwXSxbMjIwNyw1LDBdXSxbMyw3NzgyXV0=';

// Captured Copy hrefs above are real; this DOM around them is an offline test double.
const scripts=decodeURIComponent(bookmark.slice('javascript:'.length));
const row=(href,visible=true)=>Object.assign(new URL(href),{getClientRects:()=>visible?[{}]:[],closest:()=>null});
async function click(href,path,extras=[],origin='https://overframe.gg',blocked=false){
  let text='',prompted='',alerts=[];
  const loc=new URL(origin+path+'?ignore=private');
  const doc={title:'6 Forma Example',querySelector:()=>({innerText:'Fixture build'}),
    querySelectorAll:()=>[row(href),...extras]};
  runInNewContext(scripts,{location:loc,document:doc,getComputedStyle:()=>({visibility:'visible'}),
    navigator:{clipboard:{writeText:async t=>{if(blocked)throw Error();text=t;}}},alert:x=>alerts.push(x),prompt:(_,value)=>{prompted=value;}});
  await new Promise(resolve=>setImmediate(resolve));
  return {text,prompted,alerts};
}
const catalog=new Map([61,53].map(n=>[ids[n],{id:ids[n],kind:'equipment',category:'Warframes',
  sockets:['aura','exilus'],max_capacity:60}]));
const offline=()=>assert.fail('Network not allowed');
test('real Volt Prime Copy: exact ten playable cells, ranks, polarities and separate arcanes',async()=>{
  const path='/build/1063524/volt-prime/volt-prime-base/';
  const {text}=await click(volt,path,[row(saryn,false)]);
  assert.doesNotMatch(text,/private/);
  const b=await readExternal(text,catalog,offline),g=b.equipment[0];
  assert.equal(g.id,'/Lotus/Powersuits/Volt/VoltPrime');
  assert.deepEqual(g.slots.map(s=>s.id),[5922,800,6441,802,695,789,192,195,322,839].map(n=>ids[n]));
  assert.deepEqual(g.slots.map(s=>s.rank),[10,10,10,10,10,3,3,3,5,5]);
  assert.deepEqual(g.slots.map(s=>s.polarity),['naramon','madurai','vazarin','naramon','none','naramon','zenurik','none','naramon','naramon']);
  assert.equal(g.setup.forma,null);assert.equal(g.capacity,60);
  assert.ok(b.source.notes.some(n=>n.includes('6')));assert.ok(b.source.notes.some(n=>n.includes(ids[2161])));
  assert.deepEqual(readDraft(exportBuild(b),catalog),b);
  assert.equal((await click(volt,path,[],undefined,true)).prompted,text);
  assert.equal((await click(volt,path,[row(saryn)])).text,'');
  assert.equal((await click(volt,path,[],'https://overframe.gg.invalid')).text,'');
});
test('second real Saryn Prime Copy; synthetic gap stays at the original position',async()=>{
  const path='/build/1063822/saryn-prime/';
  const b=await readExternal((await click(saryn,path)).text,catalog,offline);
  assert.equal(b.equipment[0].id,'/Lotus/Powersuits/Saryn/SarynPrime');
  assert.ok(b.source.notes.some(n=>n.includes('Helminth')&&n.includes('7782')));
  const payload=JSON.parse(atob(volt.split('?bs=')[1]));payload[4][1]=[0,0,4];
  const gap=volt.split('?bs=')[0]+'?bs='+btoa(JSON.stringify(payload));
  const g=(await readExternal((await click(gap,'/build/1063524/volt-prime/')).text,catalog,offline)).equipment[0];
  assert.deepEqual(g.slots[6],{id:'',rank:0,polarity:'zenurik'});assert.equal(g.slots[7].id,ids[195]);
  payload[4][1]=[99999999,0,4];
  const bad=volt.split('?bs=')[0]+'?bs='+btoa(JSON.stringify(payload));
  await assert.rejects(readExternal((await click(bad,'/build/1063524/volt-prime/')).text,catalog,offline));
});
