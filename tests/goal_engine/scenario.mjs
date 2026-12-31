import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {controller} from '../../electron_ui/src/features/goals/controller.mjs';
import {sameStack,canOpen,nextStep} from '../../electron_ui/src/features/goals/handoff.mjs';
import {plan,ids} from '../../electron_ui/src/features/goals/engine.mjs';
import {indexIds,openLibrary,resolveBuildIds,validate} from '../../electron_ui/src/features/build-completeness/model.mjs';
import {loadout} from '../../electron_ui/src/features/build-completeness/equipment.mjs';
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
// The fixture's original quote is stale; a navigation link cannot conjure sellable stock.
assert.equal(nextStep(goal('money')).links[0].id,undefined);
const fresh=structuredClone(first);
fresh.sales=[{id:'/Lotus/Shared',stockKey:'stack',quantity:1,rank:null,charges:null,price:17}];
const sale=nextStep(plan(fresh,{order:ids,paused:{},budget:null}).goals[0]).links[0];
assert.ok(canOpen(sale)); assert.equal(sale.route,'items'); assert.equal(sale.id,'stack');
const stack={key:'stack',game_ref:'/Lotus/Shared',rank:null,charges:null};
assert.ok(sameStack(sale,stack)); assert.ok(!sameStack(sale,{...stack,charges:0}));
assert.ok(!sameStack(sale,{...stack,game_ref:'/Lotus/Other'}));
assert.ok(!canOpen({route:'market_confirm',id:'part',label:'X'}));
assert.ok(goal('wisp').actions.some(a=>a.links?.some(h=>h.mode==='craft' && h.id==='/Lotus/WispPrime')));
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

// The v1 IPC projection cannot validate a v2 rank/setup after catalog changes.
const oldGear={id:'/Lotus/StoreItems/Weapons/Ranked',kind:'equipment',group:'Primary',
  tags:[],accepts:['rifle'],sockets:[],max_capacity:80,free:1,
  stacks:[{rank:null,quantity:1}]};
const ranked={name:'Ранговый билд',equipment:[{id:oldGear.id,capacity:40,slots:[],
  setup:{rank:40,mastery:0,boosted:false,forma:5}}]};
const isolated=new Map();
const localStorage={getItem:k=>isolated.get(k)??null,setItem:(k,v)=>isolated.set(k,v)};
const savedRanked=openLibrary(localStorage).save('',ranked,new Map([[oldGear.id,oldGear]]));
const savedBytes=localStorage.getItem('tenno.builds.v1');
const rankedData=structuredClone(second);
rankedData.items.push(oldGear);
rankedData.build={items:[oldGear]};
rankedData.buildInvalid=false;
let currentRanked=rankedData;
const rankedController=controller(localStorage,async (cmd,args)=>{
  assert.equal(cmd,'goal_snapshot');
  assert.deepEqual(args.build,loadout(ranked));
  return structuredClone(currentRanked);
});
const ready=await rankedController({buildId:savedRanked});
assert.equal(ready.goals.find(g=>g.id==='build').done,1);
const newGear={...oldGear,id:'/Lotus/Weapons/Ranked',max_capacity:60};
const newCatalog=new Map([[newGear.id,newGear]]);
const normalized=resolveBuildIds(structuredClone(ranked),indexIds([newGear]));
assert.doesNotThrow(()=>validate(loadout(normalized),newCatalog));
assert.throws(()=>validate(normalized,newCatalog));
currentRanked={...rankedData,items:rankedData.items.map(row=>row.id===oldGear.id?newGear:row),
  build:{items:[newGear]}};
const rejected=await rankedController();
const rejectedBuild=rejected.goals.find(g=>g.id==='build');
assert.equal(rejectedBuild.done,null);
assert.equal(rejectedBuild.total,null);
assert.ok(rejectedBuild.actions.every(row=>row.kind==='info'));
assert.ok(rejected.warnings.some(w=>w.includes('Выбранный билд не прошёл проверку')));
assert.equal(rejected.buildId,savedRanked);
assert.equal(localStorage.getItem('tenno.builds.v1'),savedBytes);
