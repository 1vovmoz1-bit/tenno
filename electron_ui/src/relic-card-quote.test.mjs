import test from 'node:test';
import assert from 'node:assert/strict';
import { relicCardQuote } from './relic-card-quote.mjs';

test('inventory relic card shows only confirmed, dated, fresh sell prices', () => {
  const quote = {sell: 20, checked: 4050.4, status: 'fresh'};
  const now = 4100;
  assert.equal(relicCardQuote(quote, now).value, 20);
  assert.equal(relicCardQuote({...quote, sell:0}, now).value, 0);
  for (const [market, label] of [
    [{...quote,status:'stale'}, 'Устарела'],
    [{...quote,checked:now - 1200}, 'Устарела'],
    [{...quote,checked:0}, 'Нет даты'],
    [{...quote,checked:now + 5}, 'Дата в будущем'],
    [{...quote,status:'unavailable'}, ''],
    [undefined, ''], [{...quote,sell:null}, ''],
  ]) assert.deepEqual(relicCardQuote(market, now), {value:null, label});
});
