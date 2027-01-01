import test from 'node:test';
import assert from 'node:assert/strict';
import {restore,persist,defaults,exactSample,replaceMarket,startWatch,observedQuality,
  rollDiff,pastedRoll,syncRivens} from './features/rivens-contracts/explorer.mjs';

const now=1800000000000;
const pasted='Оружие: Тест\nТип: Винтовка\nРанг: 8\nЦиклы: 5\nБонус +100,0% Урон\nБонус +50% Мультивыстрел\nШтраф −30% Магазин';
const item=pastedRoll(pasted,'manual');
const offer=(i,patch={})=>({...item,family:'rifle',id:String(i),price:i*100,updated:now-60000,source:'wfm',...patch});
const storage=()=>({getItem(){return this.value;},setItem(k,v){this.value=v;}});
const from=()=>restore(storage()).session;

test('safe paste, before/after, no different weapon or rank',()=>{
  const after=pastedRoll(pasted.replace('100,0','112,5'),'after');
  assert.equal(rollDiff(item,after)[0].after,'+112,5%');
  for(const field of [{weapon:'Другое'},{family:'Пистолет'},{rank:7}])
    assert.deepEqual(rollDiff(item,{...after,...field}),[]);
  for(const invalid of ['','Урон +5%',pasted+'\nБонус 10% Урон',pasted.replace('8','9')])
    assert.throws(()=>pastedRoll(invalid,'bad'));
});

test('reject mismatched type, sign, magnitude, unit, rank, cycles and stale asks',()=>{
  const [a,...rest]=item.attributes;
  const bad=[{family:'kitgun'},{weapon:'Другой'},{rank:7},{cycles:11},{cycles:null},
    {attributes:[a,...rest.slice(0,1)]},{updated:now+1},{updated:now-31*86400000},
    ...[{positive:false},{name:'Урона'},{value:111},{unit:'x'}].map(p=>({attributes:[{...a,...p},...rest]}))];
  assert.equal(exactSample(item,bad.map((r,i)=>offer(i+1,r)),defaults(),now).rows.length,0);
  const rows=[offer(1),offer(2),offer(2),offer(3)];
  assert.deepEqual(exactSample(item,rows,defaults(),now).range,[100,300]);
  assert.equal(exactSample(item,rows,{...defaults(),ceiling:200},now).range,null);
});

test('restore only projected data, retain edits on unchanged sync, remember earlier roll on reroll',()=>{
  const db=storage(),session=from(),r={...item,key:'import-1',hidden:'private'};
  session.manual=[item];session.selected=r.key;session.query='Тест';session.pinned=['2'];session.filter.cycles=0;
  syncRivens(session,[r]);session.edits[r.key]={...session.imported[0],polarity:'test'};
  syncRivens(session,[r]);assert.equal(session.edits[r.key].polarity,'test');
  syncRivens(session,[{...r,cycles:7}]);assert.deepEqual(session.edits,{});
  assert.equal(persist(session,db),true);assert.ok(!db.value.includes('private'));
  const restored=restore(db).session;
  assert.deepEqual(restored.imported,[]);assert.equal(restored.previous,null);assert.ok(!db.value.includes('import-1'));
  assert.equal(restored.filter.cycles,0);assert.equal(restored.query,'Тест');
  assert.deepEqual(restored.pinned,['2']);assert.equal(restored.manual[0].key,'manual');
  assert.equal(persist(session,{setItem(){throw Error();}}),false);
  assert.equal(restore({getItem:()=>'{'}).error,true);
});

test('watch only alerts once per new matching ID and price, is session-only and retains manual asks and other weapons',()=>{
  const session=from(),db=storage();
  session.offers=[offer(5,{source:'manual'}),offer(6,{weapon:'Другой'})];
  session.watch=startWatch(item,defaults(),session.offers,now);
  replaceMarket(session,item,[offer(1),offer(1)],now);
  assert.match(session.alert,/совпадений: 1/);
  session.alert='';persist(session,db);
  const local=restore(db).session;
  assert.equal(local.watch,null);assert.ok(local.offers.every(o=>o.source==='manual'));
  const saved=session;
  replaceMarket(saved,item,[offer(1,{updated:now})],now);
  assert.equal(saved.alert,'');assert.equal(saved.offers.length,3);
  replaceMarket(saved,item,[offer(1,{price:80})],now);
  assert.match(saved.alert,/80 пл/);
  replaceMarket(saved,item,[],now);assert.equal(saved.offers.length,2);
});

test('no property quality without disposition, sufficient comparable spread and freshness',()=>{
  const session=from();
  const bids=Array.from({length:11},(_,i)=>offer(i+1,{attributes:[{...item.attributes[0],value:95+i},...item.attributes.slice(1)]}));
  replaceMarket(session,item,bids,now);assert.deepEqual(observedQuality(item,session,now),[]);
  replaceMarket(session,item,bids.slice(0,9),now,1.3);assert.deepEqual(observedQuality(item,session,now),[]);
  replaceMarket(session,item,bids,now,1.3);
  const q=observedQuality(item,session,now);
  assert.equal(q.length,1);assert.equal(q[0].score,'50%');
  assert.deepEqual(observedQuality(item,session,now+86400001),[]);
});

test('legacy global inventory and derived rolls never restore or survive a profile switch',()=>{
  const db=storage(), row={...item,key:'import-abc'}; db.value=JSON.stringify({imported:[row],previous:row,edits:{'import-abc':row},watch:{item:row,seen:[]},selected:row.key,alert:row.weapon,manual:[item]});
  const session=restore(db).session;
  assert.deepEqual(session.imported,[]);assert.deepEqual(session.edits,{});assert.equal(session.previous,null);
  assert.equal(session.watch,null);assert.equal(session.selected,'');assert.equal(session.alert,'');
  syncRivens(session,[row]);session.previous=row;session.selected=row.key;
  syncRivens(session,[]);assert.equal(session.previous,null);assert.equal(session.selected,'');
  assert.equal(persist(session,db),true);assert.ok(!db.value.includes('import-abc'));
});
