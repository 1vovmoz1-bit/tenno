'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const ui=path.resolve(__dirname,'..');
const source=fs.readFileSync(path.join(ui,'src/App.svelte'),'utf8');
const css=fs.readFileSync(path.join(ui,'src/theme.css'),'utf8');
const start=source.indexOf("{#if page==='Обзор'}");
const end=source.indexOf("{:else if page==='Инвентарь'}",start);
const overview=source.slice(start,end);
const banner=overview.slice(overview.indexOf('<header class="wukong-hero"'),overview.indexOf('</header>')+9);
test('overview header has no redundant breadcrumbs or edition subtitles',()=>{
  assert.doesNotMatch(banner,/WARFRAME MARKET \/ ОБЗОР|TENNO TRADE · DESKTOP EDITION|Статус:/);
  assert.doesNotMatch(source,/TENNO TRADE · DESKTOP EDITION/);
  assert.match(banner,/<h1>Торговый центр<\/h1>/);
});
test('one WFM account cluster is available on every page, outside the native drag hit area',()=>{
  const header=source.slice(source.indexOf('<div class="tenno-window-titlebar'),source.indexOf('<div id="tenno-archive"'));
  const archive=fs.readFileSync(path.join(ui,'src/archive-desktop.css'),'utf8');
  assert.match(header,/tt-title-account/);
  assert.match(header,/state\.username\|\|'Гость'/);
  assert.match(header,/onclick=\{login\}>Войти в WFM/);
  assert.match(header,/onclick=\{logout\}>Выйти/);
  assert.match(archive,/\.tt-title-account\{[^}]*-webkit-app-region:no-drag/);
  assert.match(archive,/env\(titlebar-area-width/);
  assert.equal((source.match(/class="tt-title-account"/g)||[]).length,1);
});
test('Wukong artwork, decorative line and main overview cards are intact',()=>{
  assert.match(banner,/wukong\/hero\/wukong-hero\.webp/);
  assert.match(banner,/class="hero-line"/);
  assert.match(css,/hero-divider\.svg/);
  for(const selector of ['command-stats','order-preview','activity-preview','cycles-preview'])assert.match(overview,new RegExp(selector));
  assert.doesNotMatch(overview,/Быстрые действия/);
});
