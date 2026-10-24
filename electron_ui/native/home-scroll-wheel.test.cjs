'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const app = fs.readFileSync(path.join(__dirname, '../src/App.svelte'), 'utf8');
const {installWorkspaceWheel} = require('../src/workspace-wheel.mjs');

const doc = {
  defaultView: null,
  addEventListener(name, fn) {if(name==='keydown')this.onKey=fn;},
  removeEventListener(name, fn) {if(name==='keydown' && this.onKey===fn)this.onKey=null;},
};
function createElement(parent = null, opts = {}) {
  return {
    nodeType: 1, parentElement: parent, ownerDocument: doc,
    getBoundingClientRect() {return {left:0,top:0,right:1100,bottom:800};},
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
    target, deltaY, deltaX: 0, deltaMode: 0, clientX:50, clientY:50, cancelable: true,
    defaultPrevented: false, ctrlKey: false, metaKey: false, shiftKey: false,
    preventDefault() {this.defaultPrevented = true;}, ...overrides,
  };
}

test('sidebar displays Главная but keeps Обзор internal state for timers and orders', () => {
  assert.match(app, /\{name:'Обзор',label:'Главная',icon:'◈'\}/);
  assert.match(app, /\{item\.label\|\|item\.name\}/);
  assert.match(app, /page==='Обзор'/);
  assert.match(app, /const wheelListener=installWorkspaceWheel\(workspaceElement\)/);
  assert.equal((app.match(/wheelListener\.destroy\(\)/g) || []).length, 2);
});

test('wheel moves the workspace in either direction using the active wheel capture handler', () => {
  const root = createElement(null, {scrollTop: 400, scrollHeight: 1600, clientHeight: 600});
  const card = createElement(root);
  const action = installWorkspaceWheel(root);
  assert.deepEqual(root.wheelOptions, {capture: true, passive: false});
  let e = wheel(card, 110); root.onWheel(e);
  assert.equal(root.scrollTop, 675); assert.equal(e.defaultPrevented, true);
  e = wheel(card, -110); root.onWheel(e);
  assert.equal(root.scrollTop, 400); assert.equal(e.defaultPrevented, true);
  action.destroy(); assert.equal(root.onWheel, null);
});

test('wheel capture scrolls the workspace over nested panels and clamps at boundaries', () => {
  const root = createElement(null, {scrollTop: 400, scrollHeight: 1600, clientHeight: 600});
  const panel = createElement(root, {scrollHeight: 500, clientHeight: 200, scrollTop: 150, overflowY: 'auto'});
  const inside = createElement(panel);
  installWorkspaceWheel(root);
  let e = wheel(inside, 120); root.onWheel(e);
  assert.equal(root.scrollTop, 700);
  assert.equal(panel.scrollTop, 150, 'workspace handler does not mutate nested panel');
  assert.equal(e.defaultPrevented, true);
  panel.scrollTop = 300;
  e = wheel(inside, 120); root.onWheel(e);
  assert.equal(root.scrollTop, 1000); assert.equal(e.defaultPrevented, true);
  e = wheel(inside, -120); root.onWheel(e);
  assert.equal(root.scrollTop, 700); assert.equal(e.defaultPrevented, true);
  panel.scrollTop = 0;
  e = wheel(inside, -120); root.onWheel(e);
  assert.equal(root.scrollTop, 400); assert.equal(e.defaultPrevented, true);
});

test('wheel respects keyboard zoom modifiers, cancellation and current scroll boundaries', () => {
  const root = createElement(null, {scrollTop: 0, scrollHeight: 900, clientHeight: 600});
  const panel = createElement(root, {scrollHeight: 800, clientHeight: 200, overflowY: 'auto'});
  installWorkspaceWheel(root);
  for (const flags of [{ctrlKey: true}, {metaKey: true}, {shiftKey: true}]) {
    const e = wheel(panel, -110, flags); root.onWheel(e);
    assert.equal(e.defaultPrevented, false);
    assert.equal(root.scrollTop, 0);
  }
  const horizontal = wheel(panel, -110, {deltaX:150});
  root.onWheel(horizontal);
  assert.equal(root.scrollTop, 0);
  assert.equal(horizontal.defaultPrevented, true);
  const uncancellable = wheel(panel, 110, {cancelable:false});
  root.onWheel(uncancellable);
  assert.equal(root.scrollTop, 275);
  assert.equal(uncancellable.defaultPrevented, false);
  root.scrollTop = 300;
  const select = createElement(panel); select.closest = selector => selector.includes('select') ? {tagName:'SELECT'} : null;
  const e = wheel(select, -40); root.onWheel(e);
  assert.equal(root.scrollTop, 200); assert.equal(e.defaultPrevented, true);
});
