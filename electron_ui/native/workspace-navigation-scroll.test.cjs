'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const app = fs.readFileSync(path.join(__dirname, '../src/App.svelte'), 'utf8');

function navigationContext() {
  const start = app.indexOf('  async function choosePage(name)');
  const end = app.indexOf('  async function diagnosticsAction(action)', start);
  assert.ok(start !== -1 && end > start, 'navigation handler is available');
  const context = {
    page: 'Обзор', keyword: 'old', confirmed: 'old',
    workspaceElement: {scrollTop: 235},
    state: {connected: false}, world: {cycles: [{name: 'Earth'}]},
    closeOverviewOrder() {},
    isDesktop: () => false,
    async fetchOrders() {}, async fetchStats() {}, async fetchWorld() {},
  };
  vm.runInNewContext(app.slice(start, end) + '\nthis.navigate = choosePage;', context);
  return context;
}

test('all tab transitions return shared workspace scroll to the page header', async () => {
  const context = navigationContext();
  for (const name of ['Инвентарь', 'База предметов', 'Обзор', 'Настройки']) {
    context.workspaceElement.scrollTop = 235;
    await context.navigate(name);
    assert.equal(context.workspaceElement.scrollTop, 0, `${name} begins at top`);
    assert.equal(context.page, name);
  }
});

test('workspace binding and relic shortcut use the same navigation reset', () => {
  assert.match(app, /<main class="workspace" bind:this=\{workspaceElement\}>/);
  assert.match(app, /onclick=\{\(\)=>\{choosePage\('Инвентарь'\);category='relics';\}\}/);
});
