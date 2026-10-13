'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const css = fs.readFileSync(path.resolve(__dirname, '../src/theme.css'), 'utf8');
const app = fs.readFileSync(path.resolve(__dirname, '../src/App.svelte'), 'utf8');

test('Trading table uses approved readable sizes without changing markup', () => {
  assert.match(css, /\.wukong-overview \.overview-table td\{\s*font-size:15\.5px/);
  assert.match(css, /\.wukong-overview \.overview-table th\{\s*font-size:12px/);
  assert.match(css, /\.ux-workspace \.ux-data-table td\{font-size:15px/);
  assert.match(css, /\.ux-workspace \.ux-data-table th\{font-size:12px/);
  assert.match(app, /class="overview-order-row"/);
});

test('Planet timer typography retains narrow two-column adaptation', () => {
  assert.match(css, /\.wukong-overview \.cycles-preview \.cycle-timer\{\s*font-size:19px/);
  assert.match(css, /@container \(max-width:390px\)/);
  assert.match(css, /@container \(max-width:370px\)/);
  assert.match(app, /class="cycle-list"/);
  assert.match(app, /cycleRemaining\(cycle\.expiry\)/);
});

test('Font family has offline fallback and hero keeps decorative serif style', () => {
  assert.match(css, /:root\{font-family:Inter,'Segoe UI Variable','Segoe UI',system-ui,sans-serif/);
  assert.match(css, /\.wukong-overview \.hero-copy h1,\s*\.ux-workspace \.pagehead h1\{\s*font-family:'Noto Serif Display',Georgia/);
  assert.doesNotMatch(css, /fonts\.googleapis\.com|fonts\.gstatic\.com|@import\s+url\(/);
});
