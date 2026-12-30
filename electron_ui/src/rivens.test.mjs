import test from 'node:test';
import assert from 'node:assert/strict';
import {instance,sample,ageLabel,propertyLine} from './features/rivens-contracts/rivens.mjs';

const bonus={name:'Урон',unit:'%',positive:true,value:25.5};
const penalty={name:'Магазин',unit:'%',positive:false,value:-20};
const row={key:'a',weapon:'Тест',family:'Винтовка',rank:0,cycles:3,polarity:'madurai',
  riven_state:'unveiled',attributes:[bonus,penalty]};
const now=1_000_000_000;
const offer={...row,id:'1',updated:now-7200000,price:200};

test('matching rolls preserve keys, uncertain stacks and signed display values',()=>{
  const copy=instance({...row,key:'b',uncertain:true,count:3});
  assert.notEqual(instance(row).key,copy.key);
  assert.equal(copy.uncertain,true);
  assert.equal(copy.count,3);
  assert.equal(copy.rank,0);
  assert.equal(propertyLine(bonus),'+25,5% Урон');
  assert.equal(propertyLine(penalty),'-20% Магазин');
});

test('veiled, unknown and conflicting states cannot expose or match properties',()=>{
  for(const flags of [{veiled:true},{riven_state:'veiled'},{riven_state:null}]){
    const hidden=instance({...row,...flags});
    assert.deepEqual(hidden.attributes,[]);
    assert.equal(hidden.weapon,'');
    assert.equal(sample(hidden,[offer],now).rows.length,0);
    assert.equal(sample(row,[{...offer,...flags}],now).rows.length,0);
  }
});

test('absent data, malformed prices, unrelated listings and future dates do not produce a price',()=>{
  const bad=[{price:0},{price:null},{price:-25},{price:Infinity},{updated:now+1},{id:''},
    {weapon:'Другое'},{attributes:[]},{attributes:[{...bonus,positive:false}]},{attributes:[{...bonus,unit:''}]}];
  for(const patch of bad) assert.deepEqual(sample(row,[{...offer,...patch}],now),{rows:[],range:null});
  assert.deepEqual(sample({},[],now),{rows:[],range:null});
  assert.equal(sample(row,[offer,offer],now).range,null);
});

test('latest unique asks only, age, common effects and value differences',()=>{
  const peer={...offer,id:'2',price:125,cycles:0,attributes:[{...bonus,value:30}]};
  const result=sample(row,[offer,peer,{...peer,updated:now-9000000,price:999}],now);
  assert.equal(result.rows.length,2);
  assert.deepEqual(result.range,[125,200]);
  assert.equal(ageLabel(result.rows[0].age),'2 ч назад');
  assert.ok(result.rows[1].matches.includes('Урон'));
  assert.match(result.rows[1].differences.join(' '),/Урон \+25,5% → \+30%.*Магазин.*Циклы 3 → 0/);
  assert.deepEqual(result.rows[0].differences,[]);
});
