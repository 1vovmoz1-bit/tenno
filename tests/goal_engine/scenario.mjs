import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {controller} from '../../electron_ui/src/features/goals/controller.mjs';
import {plan,ids} from '../../electron_ui/src/features/goals/engine.mjs';
import {openLibrary} from '../../electron_ui/src/features/build-completeness/model.mjs';
import api from '../../electron_ui/native/api-commands.cjs';

const [first,second]=JSON.parse(readFileSync(0,'utf8'));
const store=new Map();
const storage={getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,v)};
const start=data=>controller(storage,async command=>{
  assert.equal(command,'goal_snapshot');
  assert.ok(api.API.has(command));
  return structuredClone(data);
});
const load=start(first);
let model=await load({masteryId:'/Lotus/Volt'});
const goal=id=>model.goals.find(g=>g.id===id);
const conflict=id=>goal(id).actions.some(a=>a.kind==='conflict');
assert.equal(goal('money').done,80);
assert.equal(goal('money').total,500);
assert.equal(goal('wisp').done,1);
assert.ok(conflict('mastery'));
assert.ok(goal('mastery').actions.some(a=>a.title.includes('устарела')));
model=await load({move:'mastery',delta:-1});
assert.ok(conflict('wisp'));
assert.equal(goal('wisp').done,0);
assert.ok(!conflict('mastery'));
await load({toggle:'build'});
const restored=start(second);
model=await restored();
assert.ok(goal('build').paused);
assert.equal(model.goals[1].id,'mastery');
assert.ok(conflict('wisp'));
assert.equal(goal('money').done,80);

// Two recipes in contention for one affordable purchase after BUY commitments.
const part=second.items.find(i=>i.id==='/Lotus/Shared');
Object.assign(part,{free:0,price:15,stale:false,expires:Date.now()/1000+60});
const prefs={budget:25,order:ids,paused:{},masteryId:'/Lotus/Volt'};
model=plan(second,prefs);
assert.ok(conflict('mastery'));
assert.ok(goal('wisp').actions.some(a=>a.detail.includes('Остаток 0')));
const mod={id:'/Lotus/Mod',name:'Усиление',kind:'mod',free:2,max_rank:5,
  stacks:[{rank:0,quantity:1},{rank:5,quantity:1}]};
const gear={id:'/Lotus/Frame',kind:'equipment',free:1,stacks:[{rank:null,quantity:1}]};
second.items.push(mod,gear);
second.build={items:[mod,gear]};
second.sales=[{id:mod.id,quantity:1,rank:0,price:25}];
const build={name:'Тест',equipment:[{id:gear.id,capacity:60,slots:[{id:mod.id,rank:0,polarity:null}]}]};
model=plan(second,prefs,build);
assert.ok(conflict('build'));
assert.equal(goal('build').done,1);
model=plan(second,{...prefs,order:['build','money','mastery','wisp']},build);
assert.equal(goal('build').done,2);
assert.ok(conflict('money'));

// A saved build is taken from the actual build library, including on an ordinary reload.
storage.setItem('tenno.builds.v1',JSON.stringify([{id:'loadout',build}]));
assert.deepEqual(openLibrary(storage).list()[0].build,build);
storage.setItem('tenno.goals.v1',JSON.stringify({...prefs,paused:{},buildId:''}));
const commands=[], beforePrefs=storage.getItem('tenno.goals.v1');
const entry=controller(storage,async (cmd,args)=>{
  commands.push(cmd);
  assert.equal(cmd,'goal_snapshot');
  assert.deepEqual(args.build,build);
  return structuredClone(second);
});
model=await entry();
assert.ok(model.buildId);
assert.equal(goal('build').done,1);
model=await entry();
assert.equal(storage.getItem('tenno.goals.v1'),beforePrefs);
assert.deepEqual(commands,['goal_snapshot','goal_snapshot']);
const inactive=structuredClone(second);
inactive.finance={revenue:0,expenses:0,unknown:0,paused:false,createdAt:null};
const order=[];
const explicit=controller(storage,async (cmd,args)=>{
  order.push(cmd);
  assert.ok(api.API.has(cmd));
  if(cmd==='goal_money'){
    assert.deepEqual(args,{action:'start'}); inactive.finance.createdAt=Date.now()/1000;
    return inactive.finance;
  }
  assert.equal(cmd,'goal_snapshot'); return structuredClone(inactive);
});
model=await explicit();
assert.ok(goal('money').notStarted);
assert.ok(!goal('money').actions.some(a=>a.kind==='sell'));
model=await explicit({startMoney:true});
assert.ok(!goal('money').notStarted);
await explicit();
assert.deepEqual(order,['goal_snapshot','goal_money','goal_snapshot','goal_snapshot']);
