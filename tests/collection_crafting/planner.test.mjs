import assert from "node:assert/strict";
import test from "node:test";
import { planCrafts } from "../../electron_ui/src/features/collection-crafting/planner.mjs";

const part = (id, quantity) => ({ id, quantity });
const item = (id, quantity, recipe = null) =>
  ({ id, name: id.toUpperCase(), kind: recipe ? "item" : "component", quantity, recipe });
const recipe = (ingredients, credits = 0, seconds = 0, output = 1) =>
  ({ ingredients, credits, seconds, output });

test("nested batches share original stock and surplus across targets, without changing inventory", () => {
  const items = [
    item("a", 9, recipe([part("frame", 3), part("ore", 2)], 100, 8)),
    item("b", 0, recipe([part("frame", 2), part("ore", 4)], 30, 2)),
    item("frame", 1, recipe([part("ore", 3)], 20, 7, 4)),
    item("ore", 4),
  ];
  const targets = [part("a", 1), part("b", 1)];
  const before = structuredClone([items, targets]);
  const plan = planCrafts(items, targets);
  assert.deepEqual(plan.issues, []);
  assert.equal(plan.credits, 150);
  assert.equal(plan.seconds, 17);
  assert.equal(plan.roots[0].used, 0);
  assert.equal(plan.roots[0].children[0].batches, 1);
  assert.equal(plan.roots[1].children[0].used, 2);
  assert.equal(plan.roots[1].children[0].batches, 0);
  assert.deepEqual(plan.missing, [{ id: "ore", name: "ORE", required: 9, missing: 5 }]);
  assert.deepEqual([items, targets], before);
  assert.deepEqual(planCrafts(items, targets), plan);
});

test("direct targets use only new output, including excess from earlier batches", () => {
  const items = [
    item("bar", 5, recipe([], 11, 3, 3)),
    item("frame", 0, recipe([part("bar", 1)])),
  ];
  const plan = planCrafts(items, [part("bar", 2), part("frame", 1), part("bar", 1)]);
  assert.deepEqual(plan.roots.map(node => node.batches), [1, 1, 0]);
  assert.deepEqual(plan.roots.map(node => node.used), [0, 0, 1]);
  assert.equal(plan.credits, 11);
  assert.equal(plan.seconds, 3);
  assert.deepEqual(plan.missing, []);
});

test("additional targets ignore unknown target stock, and missing cost dimensions stay independent", () => {
  const items = [
    item("thing", null, { ingredients: [part("chip", 2)], seconds: 5 }),
    item("chip", 1, recipe([], 10, 7)),
  ];
  const plan = planCrafts(items, [part("thing", 2)]);
  assert.equal(plan.roots[0].batches, 2);
  assert.equal(plan.roots[0].children[0].batches, 3);
  assert.equal(plan.seconds, 31);
  assert.equal(plan.credits, null);
  assert.deepEqual(plan.missing, []);
  assert.deepEqual(plan.issues, []);
  const noTime = planCrafts([item("a", 0, recipe([], 0, null))], [part("a", 1)]);
  assert.equal(noTime.credits, 0);
  assert.equal(noTime.seconds, null);
});

test("unknown stock preserves uncertainty in deficits and dependent crafting costs", () => {
  const items = [
    item("thing", 0, recipe([part("ore", 2), part("ore", 5)], 7, 6)),
    item("ore", null),
  ];
  const targets = [part("thing", 1)];
  const plan = planCrafts(items, targets);
  assert.deepEqual(plan.missing, [{ id: "ore", name: "ORE", required: 7, missing: null }]);
  assert.equal(plan.roots[0].children[0].used, null);
  assert.deepEqual(plan.issues, [{ id: "ore", code: "unknown-stock" }]);
  assert.equal(plan.credits, 7);
  assert.equal(plan.seconds, 6);
  items[1].recipe = recipe([], 9, 4);
  const unknownBatches = planCrafts(items, targets);
  assert.equal(unknownBatches.roots[0].children[0].batches, null);
  assert.equal(unknownBatches.credits, null);
  assert.equal(unknownBatches.seconds, null);
});

test("a cycle terminates before promised output can fund its own recipe", () => {
  const items = [
    item("a", 0, recipe([part("b", 1)], 3, 4, 2)),
    item("b", 0, recipe([part("a", 1)])),
  ];
  const plan = planCrafts(items, [part("a", 1), part("a", 1)]);
  assert.deepEqual(plan.issues, [{ id: "a", code: "cycle" }]);
  assert.equal(plan.roots[0].children[0].children[0].missing, null);
  assert.equal(plan.roots[1].used, 0);
  assert.equal(plan.credits, null);
  assert.equal(plan.seconds, null);
  items[0].quantity = 1;
  assert.deepEqual(planCrafts(items, [part("a", 1)]).issues, []);
});

test("unknown item, absent recipe and malformed ingredient do not yield a free craft", () => {
  const items = [item("raw", 99), item("bad", 0, recipe([part("raw", -2)]))];
  const plan = planCrafts(items, [part("absent", 1), part("raw", 1), part("bad", 1)]);
  assert.deepEqual(plan.issues, [
    { id: "absent", code: "unknown-item" },
    { id: "raw", code: "missing-recipe" },
    { id: "bad", code: "invalid-recipe" },
  ]);
  assert.equal(plan.credits, null);
  assert.equal(plan.seconds, null);
  assert.equal(plan.roots[1].used, 0);
  assert.equal(plan.roots[2].batches, null);
});

test("invalid targets and unreasonable recipe expansions return explicit incomplete results", () => {
  const tooLarge = planCrafts([item("a", 0, recipe([part("b", 2)]))], [part("a", Number.MAX_SAFE_INTEGER)]);
  assert.deepEqual(tooLarge.issues, [{ id: "b", code: "limit" }]);
  assert.equal(tooLarge.credits, null);
  assert.deepEqual(planCrafts([], [null]).issues, [{ id: "", code: "invalid-quantity" }]);
  const repeated = Array.from({ length: 20 }, (_, i) =>
    item(String(i), 0, recipe([part(String(i + 1), 1), part(String(i + 1), 1)])));
  repeated.push(item("20", 0));
  assert.equal(planCrafts(repeated, [part("0", 1)]).issues[0].code, "limit");
  assert.deepEqual(planCrafts([], []), { roots: [], missing: [], credits: 0, seconds: 0, issues: [] });
});

test("recipe tree and shortages use available Russian names, unknown references remain internal", () => {
  const unknown = "/Lotus/Unmapped/Component";
  const named = "/Lotus/Unmapped/Mould";
  const ingredients = [part("ore", 2), part(unknown, 1),
    { ...part(named, 1), name_ru: "Матрица", name_en: "Mould" }];
  const items = [{ ...item("bp", 0, recipe(ingredients)), name_ru: "Чертёж" },
    { ...item("ore", 0), name: "Alloy", name_ru: "Сплав" }];
  const plan = planCrafts(items, [part("bp", 1)]);
  assert.equal(plan.roots[0].name, "Чертёж");
  const names = ["Сплав", "Неизвестный предмет", "Матрица"];
  assert.deepEqual(plan.roots[0].children.map(node => node.name), names);
  assert.deepEqual(plan.missing.map(row => row.name), names);
  assert.deepEqual(plan.missing.map(row => row.id), ["ore", unknown, named]);
  assert.equal(plan.issues.find(issue => issue.id === named).name, "Матрица");
});

import {deficit, ranked} from '../../electron_ui/src/features/collection-crafting/deficit.mjs';

test('deficits use repeated components, expire exact prices and share only identified missions',()=>{
  const x=item('x',1), y=item('y',0), z=item('z',null);
  for(const node of [x,y,z]){
    node.purchase={unit:7,expires:100};
    node.origins=[{mission:'node:example',rotation:'A',chance:15,expires:200}];
  }
  const a=item('a',0,recipe([part('x',2),part('x',3),part('y',1)]));
  const b=item('b',0,recipe([part('x',1)]));
  const c=item('c',0,recipe([part('z',1)]));
  const entries=[x,y,z,a,b,c], index=new Map(entries.map(v=>[v.id,v]));
  const plan=planCrafts(index,[part('a',1)]);
  assert.deepEqual(plan,planCrafts(entries,[part('a',1)]));
  const detail=deficit(plan,index,90);
  assert.equal(detail.cost,35);
  assert.equal(detail.total,5);
  assert.equal(detail.shared,2);
  assert.equal(detail.chance,15);
  assert.equal(deficit(plan,index,100).cost,null);
  assert.equal(deficit(plan,index,200).shared,null);
  assert.equal(deficit(planCrafts(index,[part('c',1)]),index,90).total,null);
  for(const sort of ['ready','cost'])assert.deepEqual(ranked([c,a,b],sort,index,90),[b,a,c]);
  for(const sort of ['chance','shared'])assert.equal(ranked([c,b,a],sort,index,90)[0],a);
  assert.equal(x.quantity,1);
});

test('craft shortages carry confirmed absolute counts for a read-only route preview', () => {
  const byId = new Map([
    ['alloy',{id:'alloy',quantity:420,origins:[]}],
    ['unknown',{id:'unknown',quantity:null,origins:[]}]
  ]);
  const plan={issues:[],missing:[
    {id:'alloy',required:500,missing:80}, {id:'unknown',required:3,missing:null}
  ]};
  const rows=deficit(plan,byId,0).rows;
  assert.equal(rows.get('alloy').id,'alloy');
  assert.equal(rows.get('alloy').totalNeeded,500);
  assert.equal(rows.has('unknown'),false);
});
