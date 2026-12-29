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

test('ready reference rims, plates and crests are independent assets for both exact sizes',()=>{
  const css=fs.readFileSync(path.join(root,'src/mod-frame-reforged.css'),'utf8');
  const assets=path.join(root,'public/wukong/mod-frames/reference');
  for(const rarity of ['common','uncommon','rare','legendary']){
    for(const height of [418,390]){
      for(const top of [5,15,21]){
        const filename=`rim-${rarity}-${height}-top${top}.svg`;
        const svg=fs.readFileSync(path.join(assets,filename),'utf8');
        assert.ok(svg.includes(`viewBox="0 0 232 ${height}"`),filename);
        assert.ok(svg.includes(`width="232" height="${height}"`),filename);
        assert.doesNotMatch(svg,/<(?:text|image|foreignObject|script)\b/i);
        assert.doesNotMatch(svg,/href="(?!#)/);
        assert.ok(svg.includes(`H223Q229 ${top} 229`),filename+' flat top from reference');
        assert.ok(css.includes(`url('/wukong/mod-frames/reference/${filename}')`));
      }
    }
    for(const [kind,dims] of [['category','202 26'],['capacity','48 23']]){
      const filename=`${kind}-${rarity}.svg`;
      const svg=fs.readFileSync(path.join(assets,filename),'utf8');
      assert.ok(svg.includes('viewBox="0 0 '+dims+'"'));
      assert.doesNotMatch(svg,/<(?:text|image|foreignObject|script)\b/i);
      assert.ok(css.includes(`url('/wukong/mod-frames/reference/${filename}')`));
    }
  }
  for(const f of ['amars_anguish','boreals_hatred','niras_contempt','gladiator_resolve','umbral_vitality']){
    const crest=fs.readFileSync(path.join(assets,`crest-${f}.webp`));
    assert.equal(crest.subarray(0,4).toString(),'RIFF');
    assert.equal(crest.subarray(8,12).toString(),'WEBP');
    assert.ok(css.includes(`/crest-${f}.webp'`));
  }
  assert.match(css,/--frame-height:418px/);
  assert.match(css,/--frame-height:390px/);
  assert.match(css,/width:232px/);
  assert.match(css,/clip-path:none/);
  assert.doesNotMatch(css,/clip-path:shape\(/);
  // No prototype album, game art, stats, baked item IDs, or full images as frames.
  assert.ok(fs.readdirSync(assets).every(f=>/^(rim|capacity|category|crest)-/.test(f)));
});

test('verified set identity selects only its crest, rarity remains independent and unknown stays neutral',async()=>{
  const {modFramePresentation,modFrameFamily,modFrameRarity,modFrameTypeLabel}=await import(url);
  const cases=[
    ['Amar/AmarExilusMod','amar','Common',21],
    ['Amar/AmarMeleeMod','amar','Rare',21],
    ['Amar/AmarWarframeMod','amar','Uncommon',21],
    ['Boreal/BorealExilusMod','boreal','Common',21],
    ['Boreal/BorealWarframeMod','boreal','Uncommon',21],
    ['Boreal/BorealMeleeMod','boreal','Rare',21],
    ['Nira/NiraMeleeMod','nira','Rare',21],
    ['Nira/NiraExilusMod','nira','Common',21],
    ['Nira/NiraWarframeMod','nira','Uncommon',21],
    ['Gladiator/WarframeGladiatorResolveMod','gladiator','Uncommon',15],
    ['Gladiator/WarframeGladiatorAegisMod','gladiator','Common',15],
    ['Gladiator/WarframeGladiatorFinesseMod','gladiator','Rare',15],
    ['Gladiator/MeleeGladiatorMightMod','gladiator','Uncommon',15],
    ['Gladiator/MeleeGladiatorRushMod','gladiator','Common',15],
    ['Gladiator/MeleeGladiatorViceMod','gladiator','Rare',15],
    ['Umbra/WarframeUmbraModA','umbral','Legendary',5],
    ['Umbra/WarframeUmbraModB','umbral','Legendary',5],
    ['Umbra/WarframeUmbraModC','umbral','Legendary',5]
  ];
  for(const [ref,family,rarity,top] of cases){
    const game_ref='/Lotus/Upgrades/Mods/Sets/'+ref;
    assert.deepEqual(modFramePresentation({game_ref,rarity}),{family,rarity:rarity.toLowerCase(),top,layout:'reference'});
  }
  assert.equal(modFrameFamily({name:'Мучения Амара',rarity:'Common'}),'plain');
  assert.equal(modFrameFamily({slug:'amars_anguish',rarity:'Common'}),'plain');
  assert.equal(modFrameFamily({slug:'amars_anguish',market_id:'fixture'}),'amar');
  assert.equal(modFrameFamily({game_ref:'/Lotus/Upgrades/Mods/Sets/Amar/AmarSetMod'}),'plain');
  assert.equal(modFrameFamily({name:'Архонт',rarity:'Legendary'}),'plain');
  assert.equal(modFrameRarity({rarity:'uncommon'}),'uncommon');
  assert.equal(modFrameRarity({rarity:'constructor'}),'unknown');
  assert.equal(modFrameRarity({name:'Прайм'}),'unknown');
  assert.equal(modFramePresentation({category:'requiem',rarity:'Rare'}).layout,'duo');
  assert.equal(modFramePresentation({type:'Riven Mod',rarity:'Common'}).layout,'duo');
  assert.equal(modFrameTypeLabel({game_ref:'/Lotus/Upgrades/Mods/Aura/PlayerHealthAuraMod',type:'Warframe Mod'}),'АУРА');
  assert.equal(modFrameTypeLabel({game_ref:'/Lotus/Upgrades/Mods/Sets/Nira/NiraMeleeMod',type:'Melee Mod'}),'НАБОР · ПЛЕТИ');
  assert.equal(modFrameTypeLabel({type:'Warframe Mod'}),'ВАРФРЕЙМ');
  assert.equal(modFrameTypeLabel({type:'Stance Mod'}),'СТОЙКА');
  assert.equal(modFrameTypeLabel({type:'unknown'}),'МОДИФИКАЦИЯ');
});

test('Requiem charges use actual remaining uses, not rank or a copied Fass symbol',async()=>{
  const {modFrameFamily,modRequiemCharges,modRequiemRune,modRequiemCouplets,modFrameTypeLabel}=await import(url);
  const base='/Lotus/Upgrades/Mods/Immortal/Immortal';
  for(const id of ['One','Two','Three','Four','Five','Six','Seven','Eight','Wildcard']){
    const item={game_ref:base+id+'Mod',type:'Parazon Mod',rarity:'Rare'};
    assert.equal(modFrameFamily(item),'requiem');
    assert.equal(modFrameTypeLabel(item),'ПАРАЗОН');
    assert.equal(modRequiemRune(item),id==='Six'?'./wukong/mod-frames/duo/fass-symbol.svg':'');
    for(let n=0;n<=3;n++) assert.equal(modRequiemCharges({...item,rank:99,charges:n}),n);
    for(const bad of [null,undefined,-1,4,0.5,'3',false]) assert.equal(modRequiemCharges({...item,rank:1,charges:bad}),null);
  }
  assert.equal(modFrameFamily({game_ref:'/Lotus/Upgrades/Mods/Immortal/AntivirusOneMod',name:'Xata',type:'Parazon Mod'}),'plain');
  assert.equal(modFrameFamily({name:'Реквием Фэз',type:'Rifle Mod'}),'plain');
  assert.equal(modRequiemCharges({type:'Warframe Mod',charges:3}),null);
  assert.deepEqual(modRequiemCouplets(['первая\nвторая','третья','четвёртая']),[['первая','вторая'],['третья','четвёртая']]);
  assert.deepEqual(modRequiemCouplets(['единственная строка']),[['единственная строка']]);
});
test('Riven veil labels are explicit data and authoritative type, not a title or a rarity guess',async()=>{
  const {modFrameFamily,modRivenState,modFrameTypeLabel}=await import(url);
  const item={game_ref:'/Lotus/Upgrades/Mods/Randomized/LotusRifleRandomModRare',type:'Riven Mod',rarity:'Common'};
  assert.equal(modFrameFamily(item),'riven');
  assert.equal(modFrameFamily({name:'Riven',type:'Rifle Mod',rarity:'Rare'}),'plain');
  for(const [fields,state,label] of [
    [{rank:8},'unknown','МОД РАЗЛОМА'],
    [{name:'Скрытый мод Разлома'},'unknown','МОД РАЗЛОМА'],
    [{veiled:true},'veiled','СКРЫТО'],
    [{veiled:false},'unveiled','РАСКРЫТО'],
    [{riven_state:'veiled'},'veiled','СКРЫТО'],
    [{veiled:false,riven_state:'veiled'},'unknown','МОД РАЗЛОМА'],
    [{veiled:'true'},'unknown','МОД РАЗЛОМА']
  ]){
    assert.equal(modRivenState({...item,...fields}),state);
    assert.equal(modFrameTypeLabel({...item,...fields}),label);
  }
  const assets=path.join(root,'public/wukong/mod-frames/duo');
  const css=fs.readFileSync(path.join(root,'src/mod-frame-duo.css'),'utf8');
  assert.deepEqual(fs.readdirSync(assets).sort(),[
    'fass-symbol.svg','requiem-base-390.webp','requiem-base-418.webp','riven-frame-390.webp','riven-frame-418.webp'
  ]);
  for(const family of ['requiem-base','riven-frame']) for(const height of [418,390]){
    const f=`${family}-${height}.webp`,d=fs.readFileSync(path.join(assets,f));
    assert.equal(d.subarray(0,4).toString(),'RIFF');assert.equal(d.subarray(8,12).toString(),'WEBP');
    assert.ok(css.includes(`/duo/${f}'`));
  }
  assert.match(css,/--duo-height:418px/);assert.match(css,/--duo-height:390px/);
  const card=fs.readFileSync(path.join(root,'src/ModDuoCard.svelte'),'utf8');
  assert.match(card,/charges!==null/);assert.match(card,/rivenState==='veiled'/);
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

test('primed mods use the platinum frame without recoloring an ordinary namesake',async()=>{
  const {modFramePresentation}=await import(url);
  const ordinary={name:'Мутатор: Дробовик',slug:'shotgun_ammo_mutation',market_id:'a',rarity:'Rare'};
  const prime={...ordinary,slug:'primed_shotgun_ammo_mutation',market_id:'b',rarity:null};
  assert.equal(modFramePresentation(ordinary).rarity,'rare');
  assert.equal(modFramePresentation(prime).family,'primed');
  assert.equal(modFramePresentation(prime).rarity,'legendary');
  assert.equal(modFramePresentation({name:'Мутатор Прайм: Дробовик',rarity:'Legendary'}).family,'primed');
  assert.equal(modFramePresentation({...prime,market_id:null}).family,'plain');
});

test('legacy mod image lists never fall back to a baked-in WFM card',async()=>{
  const {inventoryImageSources}=await import(pathToFileURL(path.join(root,'src/inventory-display.mjs')).href);
  for(const category of ['mods','requiem']){
    assert.deepEqual(inventoryImageSources({category,images:['clean.jpg','wfm/card.png']},x=>x),['clean.jpg']);
  }
  assert.deepEqual(inventoryImageSources({category:'prime',image:'wfm/part.png'},x=>x),['wfm/part.png']);
});
