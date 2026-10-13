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
test('WFM login remains operational, compact and anchored to left of hero',()=>{
  assert.match(banner,/hero-account-pill/);
  assert.match(banner,/state\.username\|\|'Гость'/);
  assert.match(banner,/onclick=\{login\}>WFM ВХОД/);
  assert.match(banner,/onclick=\{logout\}>ВЫХОД/);
  assert.doesNotMatch(banner,/hero-account-presence/);
  assert.match(css,/\.hero-chrome\{\s*position:absolute;z-index:5;top:14px;left:23px/);
  assert.match(css,/\.hero-account-meta\{display:flex;align-items:center/);
  assert.doesNotMatch(css,/\.hero-breadcrumb\{/);
});
test('Wukong artwork, decorative line and main overview cards are intact',()=>{
  assert.match(banner,/wukong\/hero\/wukong-hero\.webp/);
  assert.match(banner,/class="hero-line"/);
  assert.match(css,/hero-divider\.svg/);
  for(const selector of ['command-stats','order-preview','activity-preview','cycles-preview'])assert.match(overview,new RegExp(selector));
  assert.doesNotMatch(overview,/Быстрые действия/);
});
