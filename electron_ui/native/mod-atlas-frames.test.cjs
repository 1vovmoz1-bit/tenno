'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const frame=fs.readFileSync(path.join(root,'src/mod-frame-reforged.css'),'utf8');
const app=fs.readFileSync(path.join(root,'src/App.svelte'),'utf8');
const themes=['common','uncommon','rare'];

test('real modular atlas graphics replace legacy layered metal only for three original rarities',()=>{
  const tail=frame.slice(frame.indexOf('/* 2026-10-24 / Pixel-authentic atlas hardware'));
  assert.ok(tail.length>1500);
  assert.match(tail,/::before \{\s*content:none/);
  assert.match(tail,/::after \{[\s\S]*?pointer-events:none/);
  assert.match(tail,/background:var\(--mod-metal-frame\) center center \/ 100% 100% no-repeat/);
  assert.match(tail,/border-color:transparent/);
  assert.doesNotMatch(tail,/new FontFace|@import|https?:|animation:|setInterval/);
  for(const rarity of themes){
    assert.match(tail,new RegExp('data-mod-theme="'+rarity+'"'));
    assert.ok(tail.includes("--mod-metal-frame:url('/wukong/mod-frames/atlas/"+rarity+".svg')"));
  }
});

test('every rarity frame uses distinct source pixels and seven independently addressable modules',()=>{
  const payloads=[];
  for(const rarity of themes){
    const svg=fs.readFileSync(path.join(root,'public/wukong/mod-frames/atlas',rarity+'.svg'),'utf8');
    assert.match(svg,/viewBox="0 0 232 418"/);
    assert.doesNotMatch(svg,/<text\b|<foreignObject\b|РАНГ|МОДИФИКАЦИЯ|<script\b/i);
    for(const layer of ['arch','left','right','art','rank','plaque','fusion']){
      assert.match(svg,new RegExp('id="'+layer+'"'));
      assert.match(svg,new RegExp('id="cut-'+layer+'"'));
    }
    const source=svg.match(/href="data:image\/png;base64,([A-Za-z0-9+/=]+)"/);
    assert.ok(source,'missing embedded original metal texture: '+rarity);
    const png=Buffer.from(source[1],'base64');
    assert.equal(png.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
    assert.equal(png.readUInt32BE(16),232);
    assert.equal(png.readUInt32BE(20),418);
    assert.ok(png.length<50000,'large artwork is not suitable for always-open UI');
    payloads.push(source[1]);
  }
  assert.equal(new Set(payloads).size,3);
});

test('art, polarity and any available fusionLimit remain live Svelte content',()=>{
  assert.match(app,/class="tenno-mod-image"[^>]*>\{#if inventoryPicture\(selected.image\)\}/);
  assert.match(app,/class="tenno-mod-rank-value"/);
  assert.match(app,/class="tenno-mod-stats" use:fitModDescription/);
  assert.match(app,/\{#each modCardFusion as filled,i \(i\)\}/);
  assert.match(app,/\{#each modCardRankFallback as filled,i \(i\)\}/);
  const css=frame.slice(frame.indexOf('/* 2026-10-24 / Pixel-authentic atlas hardware'));
  assert.doesNotMatch(css,/(?:^|[;{])\s*(?:height|width|padding-top|flex-basis)\s*:/m);
});
