import test from 'node:test';
import assert from 'node:assert/strict';
import {searchCatalog} from './catalog-search.mjs';

test('guide searches the entire catalog in RU and EN with exact matches first', () => {
  const rows = Array.from({length:120},(_,i)=>({category:'Primary',name:'Braton Prime '+i,name_ru:'Брэйтон Прайм '+i}));
  const exact = {category:'Primary',name:'Braton Prime',name_ru:'Брэйтон Прайм'};
  const all = [...rows,exact];
  for(const query of ['BRATON   PRIME','  брэйтон прайм ', 'braton_prime']){
    const matches=searchCatalog(all,query,'all');
    assert.equal(matches.length,121);
    assert.equal(matches[0],exact);
  }
  assert.deepEqual(searchCatalog(all,'Прайм Braton 119','Primary'),[rows[119]]);
  assert.deepEqual(searchCatalog(all,'Braton','Secondary'),[]);
});

test('a richly described guide row enriched by WFM is searchable in RU and EN',()=>{
  const fish={category:'Fish',name:'Namaes',name_ru:'Намэс',ref:'/Lotus/Types/Items/Fish/Namaes',habitat:'Дувири'};
  for(const name of ['Namaes','намэс']) assert.deepEqual(searchCatalog([fish],name,'Fish'),[fish]);
});
