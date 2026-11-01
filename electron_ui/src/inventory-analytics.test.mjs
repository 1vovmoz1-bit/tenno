import test from 'node:test';
import assert from 'node:assert/strict';
import {inventoryValuation} from './inventory-analytics.mjs';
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
