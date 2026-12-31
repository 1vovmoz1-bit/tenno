import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {plan,ids} from '../../electron_ui/src/features/goals/engine.mjs';
import {controller} from '../../electron_ui/src/features/goals/controller.mjs';

for (const data of JSON.parse(readFileSync(0,'utf8'))) {
  data.finance={createdAt:1700000000,paused:false,revenue:0,expenses:0,unknown:0};
  const prefs={order:ids,paused:{},masteryId:'/Lotus/Volt',budget:null};
  const goal=(model,id)=>model.goals.find(g=>g.id===id);
  const model=plan(data,prefs);
  const sales=goal(model,'money').actions.filter(a=>a.kind==='sell');
  assert.equal(sales.length,1);
  const group=data.sales[0];
  const links=sales[0].links;
  if(group.choice==='set') assert.deepEqual(links.map(h=>[h.route,h.id]),[['market',group.marketId]]);
  else assert.deepEqual(links.map(h=>[h.route,h.id]),group.parts.map(p=>['items',p.stockKey]));
  assert.ok(sales[0].title.includes(group.choice==='set'?'комплект':'по частям'));
  assert.ok(sales[0].detail.includes(group.price+' пл.'));
  assert.equal(goal(model,'wisp').done,0);
  // Higher-priority Wisp uses one barrel. Do not sell the incomplete option
  // or pre-consume its blueprint: it must remain for the third goal.
  const swapped=plan(data,{...prefs,order:['wisp','money','mastery','build']});
  assert.equal(goal(swapped,'wisp').done,1);
  assert.ok(!goal(swapped,'money').actions.some(a=>a.kind==='sell'));
  assert.ok(goal(swapped,'money').actions.some(a=>a.kind==='conflict'));
  assert.ok(goal(swapped,'mastery').actions.some(a=>a.title.startsWith('Скрафтить · Вольт')));
  const map=new Map(),storage={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};
  const projected=await controller(storage,async()=>structuredClone(data))({masteryId:'/Lotus/Volt'});
  assert.equal(projected.expires,data.sourceExpires);
}
