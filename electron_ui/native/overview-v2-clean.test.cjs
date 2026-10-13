'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ui = path.resolve(__dirname, '..');
const source = fs.readFileSync(path.join(ui, 'src', 'App.svelte'), 'utf8');
const styles = fs.readFileSync(path.join(ui, 'src', 'theme.css'), 'utf8');
const overview = source.slice(source.indexOf("{#if page==='Обзор'}"), source.indexOf("{:else if page==='Инвентарь'}"));
const settings = source.slice(source.indexOf("{:else if page==='Настройки'}"));

test('V2 overview removes redundant captions without changing page structure', () => {
  assert.doesNotMatch(overview, /Состояние системы|system-preview|overviewDiagnostics/);
  assert.doesNotMatch(source, /MARKET COMMAND CENTER|РАБОЧАЯ ОБЛАСТЬ|WARFRAME MARKET <span>/);
  assert.doesNotMatch(overview, /Ваши ордера, обращения и состояние торговли|class="hero-state"/);
  assert.match(overview, /<h1>Торговый центр<\/h1>/);
  assert.match(overview, /command-stats/);
  assert.match(overview, /order-preview/);
  assert.match(overview, /activity-preview/);
  assert.match(overview, /cycles-preview/);
});

test('V2 decorative flourish remains present and drawable', () => {
  assert.match(overview, /<div class="hero-line" aria-hidden="true"><\/div>/);
  assert.match(styles, /hero-divider\.svg/);
  assert.ok(fs.statSync(path.join(ui, 'public', 'wukong', 'ui', 'hero-divider.svg')).size > 0);
  assert.ok(fs.statSync(path.join(ui, 'public', 'wukong', 'hero', 'wukong-hero.webp')).size > 0);
});

test('WFM, sound and EE.log diagnostics remain in Settings', () => {
  assert.match(settings, /Диагностика/);
  assert.match(settings, /Найдено WFM-меток/);
  assert.match(settings, /Проверить уведомление и звук/);
  assert.match(settings, /Завершить WFM-сессию/);
});
