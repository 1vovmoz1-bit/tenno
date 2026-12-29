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

test('standard metal shells keep their assembly and every item-dependent field separate',()=>{
  const themes=fs.readFileSync(path.join(root,'src/mod-card-themes.css'),'utf8');
  for(const rarity of ['common','uncommon','rare']){
    const svg=fs.readFileSync(path.join(root,'public/wukong/mod-frames',rarity+'.svg'),'utf8');
    assert.match(svg,/<svg[^>]+viewBox="0 0 232 418"/);
    assert.doesNotMatch(svg,/<(?:text|image|foreignObject|rect)\b/i);
    assert.doesNotMatch(svg,/href="(?!#)/);
    assert.ok(themes.includes(`url('/wukong/mod-frames/${rarity}.svg')`));
    const groups=['arch','side-posts','rank-plate','art-bezel','type-plate','fusion-base','inlays'];
    for(const id of groups) assert.ok(svg.includes(`<g id="${id}">`),`${rarity}: ${id}`);
    const ids=new Set([...svg.matchAll(/ id="([^"]+)"/g)].map(match=>match[1]));
    for(const [,id] of svg.matchAll(/href="#([^"]+)"/g)) assert.ok(ids.has(id),id);
    assert.match(svg,/id="art-bezel"[^]*?fill-rule="evenodd"/);
  }
  for(const name of ['primed','riven','requiem']){
    assert.ok(!themes.includes(`/mod-frames/${name}.svg`));
  }
});

test('each supported cap draws exactly its verified divisions and progress',async()=>{
  const {modFusionPips,modUnverifiedRankTicks}=await import(url);
  for(const limit of [3,5,10]){
    for(const rank of [0,Math.floor(limit/2),limit]){
      const item={rank,fusion_limit:limit};
      const pips=modFusionPips(item);
      assert.equal(pips.length,limit);
      assert.equal(pips.filter(Boolean).length,rank);
      assert.deepEqual(modUnverifiedRankTicks(item),[]);
    }
  }
  for(const item of [{rank:0,fusion_limit:0},{rank:1,fusion_limit:0},{rank:6,fusion_limit:5}]){
    assert.deepEqual(modFusionPips(item),[]);
    assert.deepEqual(modUnverifiedRankTicks(item),[]);
  }
});

test('color markup cannot leak into localized effects or change rank values',async()=>{
  const {sanitizeModCardLines}=await import(url);
  const {descriptionLines}=await import(pathToFileURL(path.join(root,'src/mod-description-fit.mjs')).href);
  const stats=Array.from({length:6},(_,i)=>[`<DT_FIRE_COLOR>+${10*(i+1)}%</DT_FIRE_COLOR> к скорострельности`]);
  for(const rank of [0,3,5]){
    assert.deepEqual(sanitizeModCardLines(descriptionLines({stats,rank})),[`+${10*(rank+1)}% к скорострельности`]);
  }
  assert.deepEqual(sanitizeModCardLines(['|DT_FIRE_COLOR| +30% к урону','{DT_FIRE_COLOR}',
    'DT_FIRE_COLOR Урон','[DT_FIRE_COLOR] Огонь']),['+30% к урону','Урон','Огонь']);
});
