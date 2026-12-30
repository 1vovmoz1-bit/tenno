<script>
  import {catalogImage} from '../../catalog-search.mjs';
  import {modFramePresentation, modPolarity} from '../../mod-card-theme.mjs';
  import {collectionName} from '../collection-crafting/labels.mjs';
  import {polarities,socketAt} from './model.mjs';
  import RankPips from './RankPips.svelte';

  let {gear, part, catalog, position, labels, mismatch, onmoddrop, onselect}=$props();
  const equipment=$derived(catalog.get(gear.id));
  // Keep the catalog indices even when Jade has two auras or an import has stale slots.
  const sockets=$derived((equipment?.sockets ?? []).map((_,i)=>8+i));
  const upper=$derived(sockets.filter(i=>['aura','stance'].includes(socketAt(equipment,i))));
  const side=$derived(sockets.filter(i=>['normal','exilus'].includes(socketAt(equipment,i))));
  const extras=$derived(gear.slots.map((_,i)=>i).filter(i=>i>=8 && !upper.includes(i) && !side.includes(i)));
  const metals={common:'Обычный',uncommon:'Необычный',rare:'Редкий',legendary:'Легендарный'};
  function stateText(row,rarity) {
    if(row.status==='unknown')return metals[rarity] ?? '';
    if(row.status==='upgrade')return '↑ Прокачать';
    if(row.stale)return 'Цена устарела';
    if(row.status==='missing')return row.platinum==null?'Нет в запасе':'Нет · '+row.platinum+' пл.';
    if(row.status==='ready')return '✓ Готово';
    return labels[row.status];
  }
</script>

{#snippet artwork(item)}
  <span class="artwork">
    {#key item.id}
      {#if catalogImage(item.image)}
        <img draggable="false" src={catalogImage(item.image)} alt="" onerror={e=>e.currentTarget.hidden=true}/>
      {/if}
      <span class="fallback">◇</span>
    {/key}
  </span>
{/snippet}

{#snippet cell(i,area)}
  {@const slot=gear.slots[i]}
  {@const row=part.slots[i]}
  {@const mod=catalog.get(slot?.id)}
  {@const socket=socketAt(equipment,i)}
  {@const label=socket==='aura' ? (upper.length>1?'Аура '+(upper.indexOf(i)+1):'Аура') :
    socket==='stance'?'Стойка':socket==='exilus'?'Эксилус':'Слот '+(i+1)}
  {@const title=!slot?.id ? label : mod ? collectionName(mod) : slot.id.split('/').at(-1) || 'Неизвестный мод'}
  {@const polarity=polarities[slot?.polarity] ?? 'Полярность неизвестна'}
  {@const symbol=slot?.polarity==='none'?'○':modPolarity(slot)?.glyph ?? '?'}
  {@const rankText=slot?.rank+'/'+(mod?.max_rank ?? '?')}
  {@const issue=row?.invalidReason || (mismatch.includes(i)?'Несовместим':'')}
  {@const rarity=mod && modFramePresentation({...mod,game_ref:slot.id}).rarity}
  {@const info=slot?.id ? title+' · ранг '+rankText+' · '+(issue || labels[row.status])+' · '+polarity : 'Свободно · '+polarity}
  <button class="slot" class:vacant={!slot?.id} class:strip={area==='upper'} class:extra={area==='extra'}
    data-rarity={rarity}
    data-state={issue?'missing':row?.status} aria-pressed={i===position}
    title={info} aria-label={label+' · '+info} onclick={()=>onselect(i)}
    draggable={!!slot?.id} ondragstart={event=>event.dataTransfer.setData('application/x-tenno-slot',String(i))}
    ondragover={event=>event.preventDefault()} ondrop={event=>onmoddrop(event,i)}>
    {#if area==='extra'}
      <span class="overflow-name">{i+1} · {slot?.id ? title : 'Лишний'}</span>
    {:else if area==='upper'}
      {#if slot?.id}
        <span class="portrait">
          {@render artwork(mod ?? slot)}
          <span class="rim" aria-hidden="true"></span>
        </span>
      {:else}
        <span class="plus">＋</span>
      {/if}
      <span class="banner">
        <span class="heading">
          <span>{label}</span>
          <span class="socket-polarity" title={'Полярность слота · '+polarity}>{symbol}</span>
          {#if slot?.id}<span class="target">{rankText}</span>{/if}
        </span>
        {#if slot?.id}
          <span class="caption">{issue ? 'Исправить · ' : ''}{title}</span>
          <span class="strip-pips"><RankPips rank={slot.rank} limit={mod?.max_rank}/></span>
        {:else}
          <span class="hint">{slot?.polarity ? polarity : 'Выбрать мод'}</span>
        {/if}
      </span>
    {:else}
      <span class="mount" aria-hidden="true">
        <span class="socket-number">{String(i+1).padStart(2,'0')}</span>
        <span class="bridge"></span>
        <span class="socket-polarity" title={'Полярность слота · '+polarity}>{symbol}</span>
      </span>
      {#if slot?.id}
        <span class="mod-face">
          <span class="surface">
            {@render artwork(mod ?? slot)}
            <span class="copy">
              <span class="slot-name" class:long={title.length>12}>{title}</span>
              <span class="slot-state">{row.invalidReason ? 'Исправить' : issue || stateText(row,rarity)}</span>
            </span>
          </span>
          <span class="rim" aria-hidden="true"></span>
          <span class="rank">{rankText}</span>
          {#if mod}<span class="cost" title="Эффективная ёмкость в слоте и полярность мода">{row.drain ?? '?'} {modPolarity(mod)?.glyph ?? '?'}</span>{/if}
          <span class="pips"><RankPips rank={slot.rank} limit={mod?.max_rank}/></span>
        </span>
      {:else}
        <span class="placeholder">
          <span class="plus">＋</span>
          <span>{title}</span>
          <span>{slot?.polarity?polarity:'Выбрать мод'}</span>
        </span>
      {/if}
    {/if}
  </button>
{/snippet}

<div class="slots" role="group" aria-label="Слоты модов">
  {#if upper.length}
    <div class="upper">
      {#each upper as i (i)}{@render cell(i,'upper')}{/each}
    </div>
  {/if}
  <div class="arsenal">
    <div class="core">
      {#each Array(8) as _,i}{@render cell(i,'core')}{/each}
    </div>
    {#if side.length}
      <div class="side">
        {#each side as i (i)}
          {#if socketAt(equipment,i)==='exilus' && gear.slots[i]?.id}<span class="side-label">Эксилус</span>{/if}
          {@render cell(i,'side')}
        {/each}
      </div>
    {/if}
  </div>
  {#if extras.length}
    <div class="extras" role="group" aria-label="Лишние слоты из билда">
      {#each extras as i (i)}{@render cell(i,'extra')}{/each}
    </div>
  {/if}
</div>

<style>
  .slots {
    display:flex;flex-direction:column;container-type:size;
    --gap:clamp(4px,1.1cqw,8px);
    min-height:0;min-width:0;flex:1;gap:var(--gap);padding:var(--gap);margin:0 -4px;
    background:linear-gradient(140deg,#334345,#101f22 34%,#182c2f 70%,#2f4242);
    border-radius:7px;box-shadow:inset 0 1px #b4b39b88,inset 0 -2px #030909,0 3px 6px #0007;
  }
  .arsenal,.upper,.side {display:flex;gap:var(--gap);min-height:0;justify-content:center}
  .arsenal {flex:1}
  .core {
    display:grid;grid-template-columns:repeat(4,minmax(0,1fr));grid-template-rows:repeat(2,minmax(0,1fr));
    flex:1;min-width:0;gap:var(--gap);
  }
  .upper {flex:0 0 clamp(48px,16cqh,76px)}
  .side {flex:0 0 calc((100% - 4 * var(--gap)) / 5);flex-direction:column;position:relative}
  .side .slot {flex:0 1 calc((100% - var(--gap)) / 2)}
  .side-label {
    position:absolute;bottom:calc(75% + 6px);width:100%;text-align:center;color:#f8e3b4;
    font:600 clamp(10px,2.7cqw,13px)/1.2 Manrope,"Segoe UI",sans-serif;
  }
  .extras {display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:var(--gap)}
  .slot.extra {height:24px;padding:0 4px;color:#ffad90;border:1px solid #ae724c;font-size:11px}
  .overflow-name,.caption,.hint {overflow:hidden;white-space:nowrap;text-overflow:ellipsis;display:block}
  .slot.strip {
    display:flex;align-items:center;justify-content:center;flex:0 1 270px;gap:7px;
    padding:2px 8px;border-color:#93805d;color:var(--gold);
  }
  .strip::before,.strip::after,.extra::before,.extra::after {display:none}
  .strip .portrait {
    height:100%;aspect-ratio:232/390;flex:none;position:relative;container-type:size;
    border-radius:3px;background:var(--tint);
  }
  .strip .artwork {inset:1px;mask-image:none}
  .strip .fallback {font-size:16px}
  .strip .banner {display:flex;flex-direction:column;text-align:left;gap:clamp(2px,5cqh,5px);min-width:0}
  .strip:not(.vacant) .banner {flex:1}
  .heading {display:flex;align-items:center;gap:6px;line-height:1;font-size:clamp(11px,6cqw,13px)}
  .target {margin-left:auto;font-variant-numeric:tabular-nums;color:#e4fcff}
  .caption {color:var(--metal);font-size:clamp(11px,6cqw,14px)}
  .hint {color:var(--dim);font-size:11px}
  [data-state=missing] .caption {color:#ffb598}
  .strip-pips {height:clamp(5px,10cqh,7px);max-width:145px;width:100%;align-self:center}
  .slot {
    --rim-url:url('/wukong/mod-frames/reference/rim-uncommon-390-top5.svg');
    --metal:#dbe5ed;--tint:#22313e;--shadow:#101b22;
    position:relative;container-type:size;isolation:isolate;display:block;margin:0;padding:0;
    min-height:0;min-width:0;max-width:none;cursor:pointer;outline-offset:1px;
    border:1px solid #050f10;border-radius:5px;color:var(--metal);text-align:center;
    background:linear-gradient(to bottom,#0b1719,#162326 77%,#101a1d);
    box-shadow:inset 0 4px 8px #000d,inset 1px 0 5px #000b,0 1px #96a39d56;
    font:600 12px/1.2 Manrope,"Segoe UI",sans-serif;letter-spacing:normal;
    transition:box-shadow .16s ease;
  }
  .slot[data-rarity=rare] {
    --rim-url:url('/wukong/mod-frames/reference/rim-rare-390-top5.svg');
    --metal:#ffe8b5;--tint:#44301e;--shadow:#20170f;
  }
  .slot[data-rarity=common] {
    --rim-url:url('/wukong/mod-frames/reference/rim-common-390-top5.svg');
    --metal:#f3d9c9;--tint:#422c29;--shadow:#241817;
  }
  .slot[data-rarity=legendary] {
    --rim-url:url('/wukong/mod-frames/reference/rim-legendary-390-top5.svg');
    --metal:#f6f7ff;--tint:#302b41;--shadow:#191629;
  }
  .mount {position:absolute;inset:1px 5% auto;height:clamp(14px,10cqh,23px);
    display:flex;align-items:center;gap:7%;color:#b9c9c4;line-height:1;font-size:clamp(10px,9cqw,12px)}
  .socket-number {color:#b4c6bf;font-size:.95em;letter-spacing:.08em;font-variant-numeric:tabular-nums}
  .socket-polarity {min-width:1.55em;text-align:center;color:#edd6ac;font-weight:800;
    background:linear-gradient(#151d1d,#293534);box-shadow:inset 0 1px 3px #0009,0 1px #ac976880;
    padding:1px 3px;border-radius:2px}
  .bridge {flex:1;height:3px;background:#081113;box-shadow:0 1px #78817d61,inset 0 1px #010707}
  .mod-face {position:absolute;inset:clamp(16px,11cqh,25px) 5.5% 4.5%;display:block;container-type:size;
    border-radius:5px;box-shadow:0 3px 5px #000e,0 0 0 1px #050908}
  .slot::before,.slot::after {content:"";position:absolute;z-index:2;top:51%;width:5.5%;height:17%;
    background:linear-gradient(#96836a,#574e42 10%,#2c393b 30%,#222c2d 72%,#635949 95%,#1a1b19);
    border:1px solid #101515;box-shadow:0 2px 3px #000c;pointer-events:none}
  .slot::before {left:0;border-radius:0 3px 3px 0}
  .slot::after {right:0;border-radius:3px 0 0 3px}
  .surface {position:absolute;inset:2% 1.8% 3.5%;display:block;overflow:hidden;border-radius:5px;
    background:linear-gradient(to bottom,var(--tint) 48%,var(--shadow))}
  .artwork {position:absolute;inset:0 0 29%;display:grid;place-items:center;
    mask-image:linear-gradient(black 63%,transparent 100%)}
  .artwork img {height:100%;width:100%;min-height:0;min-width:0;position:absolute;inset:0;object-fit:cover;object-position:50% 35%}
  .artwork img:not([hidden])+.fallback {display:none}
  .fallback {font-size:35px;opacity:.5}
  .copy {position:absolute;inset:51% 2% 8%;display:grid;grid-template-rows:minmax(0,1fr) auto;
    align-items:center;text-shadow:0 1px 3px #000;background:linear-gradient(transparent,var(--shadow) 74%)}
  .slot-name {font-size:clamp(11px,11.3cqw,15px);line-height:1.16;font-weight:700;overflow-wrap:anywhere;
    max-height:2.32em;overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;text-wrap:balance}
  .slot-name.long {font-size:clamp(10.4px,10.2cqw,13px)}
  .slot-state {color:var(--dim);font-size:clamp(10.5px,10cqw,12px);white-space:nowrap;line-height:1.25;
    overflow:hidden;text-overflow:ellipsis}
  [data-state=ready] .slot-state {color:#9fe8cd}
  [data-state=upgrade] .slot-state {color:#ffda8a}
  [data-state=missing] .slot-state {color:#ffad90}
  .rim {pointer-events:none;position:absolute;width:232px;height:390px;left:50%;top:50%;
    transform:translate(-50%,-50%) scale(calc(100cqw / 232px),calc(100cqh / 390px));
    background:var(--rim-url) center/100% 100% no-repeat}
  .rank,.cost {position:absolute;top:5%;background:#030b0edb;color:#fff4db;line-height:1.5;
    font-size:clamp(10px,9.5cqw,12px);font-variant-numeric:tabular-nums;padding-inline:5px}
  .rank {left:2%;border-radius:0 4px 4px 0}
  .cost {right:2%;font-weight:800;border-block:1px solid var(--metal);border-radius:5px 0 0 5px}
  .pips {position:absolute;bottom:2.4%;inset-inline:12%;height:clamp(5px,4.5cqh,8px)}
  @container (max-height:125px) {
    .copy {top:39%;bottom:10%}
    .slot-name {font-size:11px}
    .slot-state {font-size:10px}
  }
  @container (max-height:88px) {
    .copy {top:32%;bottom:12%}
    .slot-name,.slot-name.long {font-size:10px}
  }
  @container (max-width:78px) {
    .mod-face .rank,.mod-face .cost {padding-inline:1.5px;letter-spacing:-.2px}
    .slot-state {font-size:10px;letter-spacing:-.25px}
    .placeholder {inset:19px 4% 4%;gap:3px}
    .placeholder span:last-child {line-height:1.1}
    .plus {font-size:19px}
  }
  @container (max-height:72px) {
    .mod-face .copy {top:38%;bottom:14%}
    .mod-face .slot-name {-webkit-line-clamp:1;max-height:1.16em}
  }
  .slot:hover,.slot:focus-visible {outline:1px solid #e1c38a}
  .slot[aria-pressed=true] {border-color:#86dcbf;background:linear-gradient(#1b4d46,#102724);
    box-shadow:inset 0 0 9px #57d9ad75,0 0 7px #43cbac60,0 0 0 1px #56ad95}
  .slot[aria-pressed=true] .mount span {color:#caffee}
  .slot[aria-pressed=true] .bridge {background:#7fe4c4;box-shadow:0 0 6px #39c29e}
  .slot[aria-pressed=true]::before,.slot[aria-pressed=true]::after {
    background:linear-gradient(#c0f6db,#3c9480 22%,#24574e 70%,#79cdb2)}
  .vacant {background:radial-gradient(ellipse,#26504a45,transparent 70%),#05141769;border:1px solid #ab94644f}
  .placeholder {position:absolute;inset:17% 7% 6%;display:flex;flex-direction:column;justify-content:center;align-items:center;
    gap:6px;border:1px solid #aa925a2b;color:var(--gold);font-size:clamp(11px,10cqw,14px)}
  .placeholder span:last-child {color:var(--dim);font-size:clamp(10px,9cqw,12px)}
  .plus {display:grid;place-items:center;color:var(--jade);font-size:23px}
  @media (max-width:1180px) {
    .mod-face {inset-inline:4%;bottom:3.5%}
    .slot::before,.slot::after {width:4%}
    .slot-name {letter-spacing:-.2px}
    .slot-name.long {letter-spacing:-.35px}
    .rank,.cost {padding-inline:3px}
  }
</style>
