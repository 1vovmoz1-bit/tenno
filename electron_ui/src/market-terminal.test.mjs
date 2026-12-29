import test from 'node:test';
import assert from 'node:assert/strict';
import {orderIssue, quoteIsFresh, variantFields, variantText} from './market-terminal.mjs';

const item = {tradable:true, max_rank:2, max_charges:0, subtypes:['small', 'large']};
const draft = {item, fields:variantFields(item), variant:{rank:0, charges:0, subtype:'large'},
  side:'buy', price:19, quantity:6, perTrade:3, available:0};

test('terminal keeps rank zero, exact subtype and zero-only charge ranges distinct from browsing all variants', () => {
  assert.deepEqual(draft.fields.map(f => f.options), [[0, 1, 2], [0], ['small', 'large']]);
  assert.equal(variantText(draft.variant, {large:'Большой размер'}), 'Ранг 0 · Заряды 0 · Большой размер');
  assert.equal(variantText({subtype:'new_wire_type'}), 'Другой вариант');
  assert.deepEqual(variantFields({max_rank:null, max_charges:null}), []);
  for (const variant of [{rank:0}, {...draft.variant, rank:'0'}, {...draft.variant, subtype:'unknown'}]) {
    assert.match(orderIssue({...draft, variant}), /вариант/);
  }
});

test('BUY is available without stock, SELL is limited to the exact available quantity after reserves', () => {
  assert.equal(orderIssue(draft), '');
  assert.equal(orderIssue({...draft, available:null}), '');
  for (const available of [null, 0, 5]) assert.ok(orderIssue({...draft, side:'sell', available}));
  assert.equal(orderIssue({...draft, side:'sell', available:6}), '');
  assert.ok(orderIssue({...draft, item:{tradable:null}}));
  for (const changes of [{price:0}, {price:1.5}, {quantity:0}, {quantity:7}, {perTrade:7}]) assert.ok(orderIssue({...draft, ...changes}));
});

test('quotes expire exactly at their server deadline and stale fallback quotes cannot authorize a draft', () => {
  const book = {checked:100, ttl:90, stale:false};
  assert.equal(quoteIsFresh(book, 189999), true);
  assert.equal(quoteIsFresh(book, 190000), false);
  assert.equal(quoteIsFresh({...book, stale:true}, 110000), false);
  assert.equal(quoteIsFresh({...book, checked:200}, 110000), false);
  assert.equal(quoteIsFresh({...book, checked:null}, 110000), false);
});
