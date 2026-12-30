'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const app = fs.readFileSync(path.join(__dirname, '../src/App.svelte'), 'utf8');
const {installWorkspaceWheel} = require('../src/workspace-wheel.mjs');

function createElement(parent = null, opts = {}) {
  return {
    nodeType: 1, parentElement: parent,
    scrollTop: opts.scrollTop || 0, scrollHeight: opts.scrollHeight || 100,
    clientHeight: opts.clientHeight || 100, overflowY: opts.overflowY || 'visible',
    contains(target) {for (let el = target; el; el = el.parentElement) if (el === this) return true; return false;},
    closest() {return null;},
    addEventListener(name, fn, opts) {this.onWheel = fn; this.wheelOptions = opts;},
    removeEventListener(name, fn, capture) {if (this.onWheel === fn && capture) this.onWheel = null;},
  };
}
function wheel(target, deltaY, overrides = {}) {
  return {
    target, deltaY, deltaX: 0, deltaMode: 0, cancelable: true,
    defaultPrevented: false, ctrlKey: false, metaKey: false, shiftKey: false,
    preventDefault() {this.defaultPrevented = true;}, ...overrides,
  };
}

test('sidebar displays Главная but keeps Обзор internal state for timers and orders', () => {
  assert.match(app, /route=\$state\('overview'\)/);
  const {routes}=require('../src/navigation.mjs');
  assert.equal(routes.get('overview').section.label,'Главная');
  assert.equal(routes.get('overview').scene,'Обзор');
  assert.match(app, /\{item\.label\}/);
  assert.match(app, /page==='Обзор'/);
  assert.match(app, /const wheelListener=installWorkspaceWheel\(workspaceElement\)/);
  assert.equal((app.match(/wheelListener\.destroy\(\)/g) || []).length, 2);
});

test('wheel moves the workspace naturally above ordinary cards in either direction', () => {
  const root = createElement(null, {scrollTop: 400, scrollHeight: 1600, clientHeight: 600});
  const card = createElement(root);
  const action = installWorkspaceWheel(root, x => x);
  assert.deepEqual(root.wheelOptions, {capture: true, passive: false});
  for (const dy of [110, -110]) {
    const e = wheel(card, dy); root.onWheel(e);
    assert.equal(e.defaultPrevented, false, 'native workspace scrolling is preserved');
  }
  action.destroy(); assert.equal(root.onWheel, null);
});

test('nested panel scrolls natively then passes wheel down or up to the workspace at its boundary', () => {
  const root = createElement(null, {scrollTop: 400, scrollHeight: 1600, clientHeight: 600});
  const panel = createElement(root, {scrollHeight: 500, clientHeight: 200, scrollTop: 150, overflowY: 'auto'});
  const inside = createElement(panel);
  installWorkspaceWheel(root, x => x);
  let e = wheel(inside, 120); root.onWheel(e);
  assert.equal(root.scrollTop, 400); assert.equal(e.defaultPrevented, false, 'inner scroll is usable');
  panel.scrollTop = 300;
  e = wheel(inside, 120); root.onWheel(e);
  assert.equal(root.scrollTop, 520); assert.equal(e.defaultPrevented, true);
  e = wheel(inside, -120); root.onWheel(e);
  assert.equal(root.scrollTop, 520); assert.equal(e.defaultPrevented, false);
  panel.scrollTop = 0;
  e = wheel(inside, -120); root.onWheel(e);
  assert.equal(root.scrollTop, 400); assert.equal(e.defaultPrevented, true);
});

test('wheel respects zoom, horizontal navigation, native input menus and scroll boundaries', () => {
  const root = createElement(null, {scrollTop: 0, scrollHeight: 900, clientHeight: 600});
  const panel = createElement(root, {scrollHeight: 800, clientHeight: 200, overflowY: 'auto'});
  panel.scrollTop = 600;
  installWorkspaceWheel(root, x => x);
  for (const flags of [{ctrlKey: true}, {metaKey: true}, {shiftKey: true}, {deltaX: 150}, {cancelable: false}]) {
    const e = wheel(panel, -110, flags); root.onWheel(e); assert.equal(e.defaultPrevented, false);
  }
  root.scrollTop = 300;
  const select = createElement(panel); select.closest = () => ({tagName: 'SELECT'});
  const e = wheel(select, -40); root.onWheel(e);
  assert.equal(root.scrollTop, 300); assert.equal(e.defaultPrevented, false);
});
