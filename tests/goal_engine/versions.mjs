import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {controller} from '../../electron_ui/src/features/goals/controller.mjs';

const [first, repeat, money, orders, held]=JSON.parse(readFileSync(0,'utf8'));
const store=new Map();
const storage={getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,v)};
const replies=[first,repeat,{...repeat,hourly:35.5},money,orders,held];
let previous;
const load=controller(storage,async (cmd,args)=>{
  assert.equal(cmd,'goal_snapshot');
  assert.deepEqual(args.known,previous);
  const next=replies.shift();
  previous=next.versions;
  return next;
});
const original=await load();
assert.equal(await load(),original);
const timed=await load();
assert.equal(timed.masteries,original.masteries);
assert.ok(timed.goals.find(g=>g.id==='money').actions.some(a=>a.detail.includes('35.5 пл./ч')));
assert.equal((await load()).goals.find(g=>g.id==='money').done,71);
assert.ok((await load()).warnings.some(w=>w.includes('30 пл.')));
assert.ok((await load()).goals.every(g=>g.actions.every(a=>a.kind!=='sell')));
