'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const root=path.resolve(__dirname,'..');
const url=pathToFileURL(path.join(root,'src/mod-card-theme.mjs')).href;

test('rank zero is visually unfilled, not rank one',async()=>{
  const {modFusionPips}=await import(url);
  assert.deepEqual(modFusionPips({rank:0,fusion_limit:5}),[false,false,false,false,false]);
});
test('real fusion limit determines count and filled ranks',async()=>{
  const {modFusionPips}=await import(url);
  assert.deepEqual(modFusionPips({rank:3,fusion_limit:5}),[true,true,true,false,false]);
  assert.deepEqual(modFusionPips({rank:5,fusion_limit:5}),[true,true,true,true,true]);
  assert.equal(modFusionPips({rank:0,fusion_limit:10}).length,10);
});
test('unknown or contradictory metadata must never fabricate a rank bar',async()=>{
  const {modFusionPips}=await import(url);
  for (const value of [
    {rank:0},{rank:5,fusion_limit:null},{rank:6,fusion_limit:5},
    {rank:-1,fusion_limit:5},{rank:0,fusion_limit:0},
    {rank:0,fusion_limit:100},{rank:0,fusion_limit:'5'},
    {rank:null,fusion_limit:5}
  ]) assert.deepEqual(modFusionPips(value),[]);
});
test('mod rank markers only render from metadata, other inventory widgets stay intact',()=>{
  const app=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
  const bridge=fs.readFileSync(path.join(root,'..','electron_bridge.py'),'utf8');
  assert.match(app,/modCardFusion=\$derived\(modFusionPips\(selected\)\)/);
  assert.match(app,/\{#if modCardFusion.length\}/);
  assert.doesNotMatch(app,/Math\.max\(3,Number\(selected\.rank/);
  assert.match(bridge,/'fusion_limit': meta\.get\('fusionLimit'\)/);
});

test('polarity uses known WFCD identifiers only',async()=>{
  const {modPolarity}=await import(url);
  assert.deepEqual(modPolarity({polarity:'madurai'}),{name:'Madurai',glyph:'V'});
  assert.deepEqual(modPolarity({polarity:'Vazarin'}),{name:'Vazarin',glyph:'D'});
  assert.equal(modPolarity({polarity:'none'}),null);
  assert.equal(modPolarity({}),null);
});
test('neutral capacity is baseDrain plus actual mod rank',async()=>{
  const {modCapacityDrain}=await import(url);
  assert.equal(modCapacityDrain({base_drain:6,rank:0,fusion_limit:5}),6);
  assert.equal(modCapacityDrain({base_drain:6,rank:3,fusion_limit:5}),9);
  assert.equal(modCapacityDrain({base_drain:6,rank:5,fusion_limit:5}),11);
});
test('unknown, incompatible or aura/stance capacity is never fabricated',async()=>{
  const {modCapacityDrain}=await import(url);
  for(const item of [
    {base_drain:null,rank:0,fusion_limit:5},
    {base_drain:6,rank:null,fusion_limit:5},
    {base_drain:6,rank:0},
    {base_drain:6,rank:6,fusion_limit:5},
    {base_drain:0,rank:0,fusion_limit:5},
    {base_drain:-4,rank:0,fusion_limit:5},
    {base_drain:6,rank:0,fusion_limit:5,type:'Aura'},
    {base_drain:6,rank:0,fusion_limit:5,type:'Stance'},
    {base_drain:6,rank:0,fusion_limit:5,category:'requiem'}
  ]) assert.equal(modCapacityDrain(item),null);
});
test('card reads WFCD fields through the existing inventory bridge',()=>{
  const app=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
  const bridge=fs.readFileSync(path.join(root,'..','electron_bridge.py'),'utf8');
  assert.match(bridge,/'polarity': meta\.get\('polarity'\)/);
  assert.match(bridge,/'base_drain': meta\.get\('baseDrain'\)/);
  assert.match(app,/modCardPolarity=\$derived\(modPolarity\(selected\)\)/);
  assert.match(app,/modCardDrain=\$derived\(modCapacityDrain\(selected\)\)/);
  assert.match(app,/modCardDrain !== null/);
});

test('legacy metadata shows achieved ranks without inventing a fusion cap',async()=>{
  const {modFusionPips,modUnverifiedRankTicks}=await import(url);
  const withoutLimit={rank:5,fusion_limit:null};
  assert.deepEqual(modFusionPips(withoutLimit),[]);
  assert.deepEqual(modUnverifiedRankTicks(withoutLimit),[true,true,true,true,true]);
  assert.deepEqual(modUnverifiedRankTicks({rank:0,fusion_limit:null}),[]);
  assert.deepEqual(modUnverifiedRankTicks({rank:5,fusion_limit:5}),[]);
  assert.deepEqual(modUnverifiedRankTicks({rank:16,fusion_limit:null}),[]);
  assert.deepEqual(modUnverifiedRankTicks({rank:5,fusion_limit:'5'}),[true,true,true,true,true]);
});

test('mod card rank styling never changes its fixed geometry or other pages',()=>{
  const app=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
  const css=fs.readFileSync(path.join(root,'src/mod-card-themes.css'),'utf8');
  assert.match(app,/data-mod-rank-stage=\{modCardRankStage\}/);
  assert.match(app,/\{#if modCardFusion\.length\}/);
  assert.match(app,/\{:else if modCardRankFallback\.length\}/);
  assert.match(app,/data-verified="false"/);
  assert.match(css,/\.tenno-item-dialog \.tenno-mod-card\[data-mod-rank-stage="max"\]/);
  assert.match(css,/\.tenno-item-dialog \.tenno-mod-card \.tenno-mod-fusion\[data-verified="false"\]/);
  assert.match(css,/\.tenno-item-dialog \.tenno-mod-card::after \{content:none\}/);
  assert.doesNotMatch(css,/height:418px|height:390px|width:232px/);
});

test('engraved metal detailing is scoped to the mod card and retains its silhouette',()=>{
  const css=fs.readFileSync(path.join(root,'src/mod-card-themes.css'),'utf8');
  const segment=css.slice(css.indexOf('/* Forged Warframe card detailing.'),css.indexOf('/* 2026-10-22 — rank hardware belongs'));
  assert.ok(segment.length>1000,'The engraved finish should be present');
  for(const detail of [
    '.tenno-item-dialog .tenno-mod-card::before',
    '.tenno-item-dialog .tenno-mod-card::after',
    '.tenno-item-dialog .tenno-mod-card .tenno-mod-rank::before',
    '.tenno-item-dialog .tenno-mod-card .tenno-mod-image::before',
    '.tenno-item-dialog .tenno-mod-card .tenno-mod-name::after',
    '.tenno-item-dialog .tenno-mod-card .tenno-mod-type::before'
  ]) assert.ok(segment.includes(detail),detail);
  assert.match(segment,/radial-gradient\(circle at 14px 96px/);
  assert.match(segment,/data-mod-rank-stage="max"/);
  assert.doesNotMatch(segment,/(?:^|[;{])\s*(?:width|height|flex-basis|min-height|max-height)\s*:\s*(?:232|418|390|167)px/m);
  assert.doesNotMatch(segment,/url\(|@import|animation:\s*infinite/);
});

test('rarity metal shells are real transparent assets, never baked UI screenshots',()=>{
  const pathRoot=path.join(root,'public/wukong/mod-frames');
  const css=fs.readFileSync(path.join(root,'src/mod-card-themes.css'),'utf8');
  const app=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
  const metal={};
  for(const rarity of ['common','uncommon','rare']){
    const source=path.join(pathRoot,rarity+'.svg');
    assert.ok(fs.existsSync(source),'Missing shell: '+rarity);
    const svg=fs.readFileSync(source,'utf8');
    metal[rarity]=svg;
    assert.match(svg,/<svg[^>]+viewBox="0 0 232 418"/);
    assert.match(svg,/Transparent ornamental shell/);
    assert.doesNotMatch(svg,/<(?:text|image|foreignObject)\b|(?:href|xlink:href)=/i);
    assert.doesNotMatch(svg,/\b(?:РАЗГОН|МОДИФИКАЦИЯ|РАНГ)\b/);
    assert.match(css,new RegExp("--mod-metal-frame:url\\('\\/wukong\\/mod-frames\\/"+rarity+"\\.svg'\\)"));
    // The SVG now owns the only structural rim; the new CSS disables competing case borders.
    assert.doesNotMatch(svg,/M116 4 C174 4 218 27 227 74|M116 10 C167 10|M20 62 C31 27/);
    assert.doesNotMatch(svg,/<(?:rect|circle)\\b/);
    assert.match(svg,/Rails are attached only to the outermost 5px/);
  }
  assert.notEqual(metal.common,metal.uncommon);
  assert.notEqual(metal.uncommon,metal.rare);
  assert.match(metal.uncommon,/#69b9d2/i);
  assert.match(metal.rare,/#fff0c8/i);
  assert.match(app,/data-mod-theme=\{modCardTheme\(selected\)\}/);
  assert.match(app,/\{#each modCardFusion as filled,i \(i\)\}/);
  assert.match(css,/\[data-mod-rank-stage="max"\]::before/);
});
test('new rarity frame CSS preserves fixed and compact mod card dimensions',()=>{
  const css=fs.readFileSync(path.join(root,'src/mod-card-themes.css'),'utf8');
  const theme=fs.readFileSync(path.join(root,'src/theme.css'),'utf8');
  const section=css.slice(css.indexOf('/* 2026-10-22 — REAL rarity frame assets'));
  assert.ok(section.length>2500);
  assert.doesNotMatch(section,/(?:^|[;{])\s*(?:width|height|padding|margin|flex-basis)\s*:/m);
  assert.doesNotMatch(section,/@import|https?:|data:image|animation:/);
  assert.match(theme,/height:418px;min-height:418px/);
  assert.match(theme,/height:390px;min-height:390px/);
  assert.match(section,/pointer-events:none/);
});

test('metal ornaments cannot cover artwork, descriptions or original arched rim',()=>{
  const css=fs.readFileSync(path.join(root,'src/mod-card-themes.css'),'utf8');
  const cssPart=css.slice(css.indexOf('/* 2026-10-22 — REAL rarity frame assets'));
  assert.ok(cssPart.includes('inset:0;z-index:0;pointer-events:none;'));
  assert.doesNotMatch(cssPart,/inset:0;z-index:2|inset 0 0 0 6px/);
  for(const rarity of ['common','uncommon','rare']){
    const svg=fs.readFileSync(path.join(root,'public/wukong/mod-frames',rarity+'.svg'),'utf8');
    assert.match(svg,/No second arch/);
    assert.doesNotMatch(svg,/stroke-width="[4-9]/);
    // The hollow rim reaches the edge but is clipped to the original 232x418 viewBox.
    assert.match(svg,/fill-rule="evenodd"/);
  }
});

test('forged reference frame keeps artwork and trading logic independent',()=>{
  const css=fs.readFileSync(path.join(root,'src/mod-frame-reforged.css'),'utf8');
  const app=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
  assert.match(app,/import '\.\/mod-frame-reforged\.css'/);
  assert.match(css,/border:3px solid transparent/);
  assert.match(css,/background:var\(--mod-metal-frame\)/);
  assert.match(css,/pointer-events:none/);
  assert.match(css,/z-index:0/);
  assert.match(css,/position:relative;z-index:1/);
  assert.doesNotMatch(css,/\.ux-inventory-sale|order_market|publish_prepared|WfmQuickQuotes/);
});

test('recessed footer separates fusion pips from lower metal without changing 232x418 geometry',()=>{
  const css=fs.readFileSync(path.join(root,'src/mod-frame-reforged.css'),'utf8');
  const app=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
  assert.match(css,/margin:5px auto 4px;padding:3px 6px;gap:4px/);
  assert.match(css,/background:linear-gradient\(180deg,#050c10 0%,#0d171c 54%,#142127 100%\)/);
  assert.match(css,/inset 0 2px 3px #000c/);
  assert.match(css,/\.tenno-mod-type \{/);
  assert.match(css,/background:linear-gradient\(180deg,#1d292c 0%,#131d21 42%,#0b1419 100%\)/);
  assert.doesNotMatch(css,/(?:width|height|flex-basis):\s*(?:232|418|390)px/);
  assert.match(app,/\{#each modCardFusion as filled,i \(i\)\}/);
  assert.match(app,/\{#each modCardRankFallback as filled,i \(i\)\}/);
  for(const rarity of ['common','uncommon','rare']){
    const svg=fs.readFileSync(path.join(root,'public/wukong/mod-frames',rarity+'.svg'),'utf8');
    assert.match(svg,/viewBox="0 0 232 418"/);
    assert.match(svg,/M116 2 C166 2 206 16 221 43/);
    assert.match(svg,/m5 382 L16 394 L23 404[\s\S]*?opacity="\.68"/);
    assert.match(svg,/M14 409 Q22 415 40 414 H192 Q210 415 218 409[^>]*stroke-width="\.95" opacity="\.34"/);
    assert.doesNotMatch(svg,/<(?:text|image|foreignObject)\b/i);
  }
});

test('forged card and SVG now share a mirror-symmetric outer clipping contour',()=>{
  const css=fs.readFileSync(path.join(root,'src/mod-frame-reforged.css'),'utf8');
  const polygon=css.match(/clip-path:polygon\(([^;]+)\);/);
  assert.ok(polygon,'The case must clip to its SVG outline rather than a conflicting CSS ellipse');
  const points=[...polygon[1].matchAll(/([\d.]+)% ([\d.]+)%/g)].map(([,x,y])=>[Number(x),Number(y)]);
  assert.ok(points.length>=50,'Enough arch samples to avoid angular corners at 232px');
  assert.equal(points[0][0],50);
  assert.equal(points.at(-1)[0],50);
  assert.equal(points[0][1],points.at(-1)[1]);
  for(const [x,y] of points){
    assert.ok(x>=0 && x<=100 && y>=0 && y<=100,'No contour vertices outside frame');
  }
  assert.match(css,/inset:-3px;border:0;border-radius:0;box-shadow:none/);
  assert.match(css,/border:3px solid transparent/);
  assert.doesNotMatch(css,/border-radius:45% 45% 23px/);
});
test('rank header fits the forged inner arch without shifting the art down',()=>{
  const css=fs.readFileSync(path.join(root,'src/mod-frame-reforged.css'),'utf8');
  assert.match(css,/padding-top:28px/);
  assert.match(css,/width:calc\(100% - 66px\);height:34px;min-height:34px/);
  assert.match(css,/grid-template-columns:27px minmax\(0,1fr\) 27px;gap:3px/);
  assert.match(css,/margin:0 auto 5px;padding:4px 4px/);
  assert.match(css,/@media\(max-height:620px\)/);
  assert.match(css,/\{padding-top:23px\}/);
  assert.match(css,/\{margin-bottom:3px\}/);
  assert.doesNotMatch(css,/width:calc\(100% - 12px\)/);
  // Artwork, texts, rarity themes and dynamic rank slots remain live.
  const app=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
  assert.match(app,/class="tenno-mod-image"/);
  assert.match(app,/\{#each modCardFusion as filled,i \(i\)\}/);
  assert.match(app,/\{#each modCardRankFallback as filled,i \(i\)\}/);
});
