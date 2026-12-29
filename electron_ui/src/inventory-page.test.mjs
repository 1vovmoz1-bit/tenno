import test from 'node:test';
import assert from 'node:assert/strict';
import {makeInventoryPager,withQuote} from './inventory-page.mjs';

function harness(){
  const timers=new Map(),calls=[],pages=[],errors=[];
  let id=0;
  const pager=makeInventoryPager({
    call:args=>new Promise(resolve=>calls.push({args,resolve:data=>resolve({ok:true,data})})),
    apply:(data,{summary})=>pages.push({data,summary}), failed:error=>errors.push(error),
    queue:(fn,delay)=>{timers.set(++id,{fn,delay});return id;},cancel:id=>timers.delete(id)
  });
  const flush=()=>{const entries=[...timers.values()];timers.clear();for(const x of entries)x.fn();};
  return {pager,calls,pages,errors,flush,timers};
}
test('out-of-order responses cannot replace a newer query; discarded after unmount',async()=>{
  const {pager,calls,pages,flush}=harness();
  pager.setQuery({sort:'name',keyword:''});flush();
  pager.setQuery({sort:'name',keyword:'тест'});flush();
  calls[1].resolve('new');await Promise.resolve();calls[0].resolve('old');await Promise.resolve();
  assert.deepEqual(pages,[{data:'new',summary:undefined}]);
  pager.setQuery({sort:'buy'});flush();pager.stop();calls[2].resolve('stale');await Promise.resolve();
  assert.equal(pages.length,1);
});
test('many quotes refresh counts once, or re-query one page when sort depends on price',async()=>{
  for(const sort of ['name','quantity','sell','buy']){
    const {pager,calls,flush,timers}=harness();
    pager.setQuery({sort,page:2,summary_only:false});flush();
    pager.quotesChanged();pager.quotesChanged();assert.equal(timers.size,1);
    flush();assert.equal(calls.length,1); // in-flight page cannot be superseded
    calls[0].resolve({});await Promise.resolve();
    flush();assert.equal(calls.length,2);
    assert.equal(calls[1].args.summary_only,sort==='name'||sort==='quantity');
    assert.equal(calls[1].args.page,2);
    pager.stop();
  }
});
test('quote patches preserve the selected detail, trading permissions and newer values',()=>{
  const item={key:'a',description:'owned',publish_eligible:false,quantity:4,price_checked:10,sell:4};
  assert.equal(withQuote(item,{key:'b',price_checked:20}),item);
  assert.equal(withQuote(item,{key:'a',price_checked:8,sell:1}),item);
  const updated=withQuote(item,{key:'a',price_checked:11,sell:7,description:'forged',quantity:1,publish_eligible:true});
  assert.deepEqual(updated,{...item,price_checked:11,sell:7});
});

test('a quote during page navigation patches the newly loaded row',async()=>{
  const {pager,calls,flush,pages}=harness();
  pager.setQuery({page:1,sort:'name',summary_only:false});flush();
  pager.quotesChanged({key:'new-page',sell:75,price_checked:10});
  calls[0].resolve({items:[{key:'new-page',sell:5,price_checked:2}]});await Promise.resolve();
  assert.equal(pages[0].data.items[0].sell,75);
  pager.stop();
});
