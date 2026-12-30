import test from 'node:test';
import assert from 'node:assert/strict';
import {inventoryValuation,overviewMetrics} from './inventory-analytics.mjs';
test('portfolio values real priced inventory only, no fictitious sold platinum',()=>{
 const items=[
  {name:'Джаху',category:'mods',quantity:4,sell:8},
  {name:'Никана',category:'parts',quantity:2,sell:10},
  {name:'Нет цены',category:'parts',quantity:2,sell:null},
  {name:'Ошибка',category:'parts',quantity:2,sell:0},
  {name:'Нет товара',category:'parts',quantity:0,sell:100}
 ];
 const v=inventoryValuation(items);
 assert.equal(v.value,52);assert.equal(v.pricedItems,2);assert.equal(v.unpricedItems,2);
 assert.equal(v.totalUnits,10);assert.equal(v.top[0].value,32);
 assert.equal(v.byCategory[0].category,'mods');
 assert.deepEqual(inventoryValuation([]).top,[]);
});
test('a guest, an unread inventory and an unpriced inventory are not known zeros',()=>{
 const empty=inventoryValuation([]);
 assert.deepEqual(overviewMetrics({},empty,null),{inventory:null,priced:null,value:null,active:null});
 const partial=inventoryValuation([{name:'Живучесть',quantity:1,sell:null}]);
 assert.deepEqual(overviewMetrics({cached_inventory:true,inventory_count:1},partial,[]),
   {inventory:1,priced:0,value:null,active:null});
 assert.deepEqual(overviewMetrics({verified:true,inventory_count:0,connected:true},empty,[]),
   {inventory:0,priced:0,value:0,active:0});
 assert.equal(overviewMetrics({connected:true},empty,[{visible:false},{visible:true}]).active,1);
});
