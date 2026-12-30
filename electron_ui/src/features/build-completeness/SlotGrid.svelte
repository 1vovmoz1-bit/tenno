<script>
  import {catalogImage} from '../../catalog-search.mjs';
  import {modFramePresentation, modFusionPips, modPolarity} from '../../mod-card-theme.mjs';
  import {collectionName} from '../collection-crafting/labels.mjs';
  import {polarities,socketAt} from './model.mjs';

  let {gear, part, catalog, position, labels, mismatch, onmoddrop, onselect}=$props();
  const offset=$derived(position>=8?8:0);
  function stateText(row, rank) {
    if(row.status==='upgrade')return '↑ '+row.ownedRank+' → '+rank;
    if(row.stale)return 'Цена устарела';
    if(row.status==='missing')return row.platinum==null?'Нет в запасе':'Нет · '+row.platinum+' пл.';
    if(row.status==='ready')return '✓ Готово';
    return labels[row.status];
  }
</script>

{#snippet mounting(index,symbol,polarity)}
  <span class="mount" aria-hidden="true">
    <span class="socket-number">{String(index+1).padStart(2,'0')}</span>
    <span class="bridge"></span>
    <span class="socket-polarity" title={'Полярность слота · '+polarity}>{symbol}</span>
  </span>
{/snippet}

<div class="slots" role="group" aria-label="Слоты модов">
  {#each Array(offset?Math.max(catalog.get(gear.id)?.sockets?.length ?? 0,gear.slots.length-8):8) as _,index}
    {@const i=offset+index}
    {@const slot=gear.slots[i]}
    {@const row=part.slots[i]}
    {@const mod=catalog.get(slot?.id)}
    {@const label=({aura:'Аура',stance:'Стойка',exilus:'Эксилус'})[socketAt(catalog.get(gear.id),i)] ?? 'Слот '+(i+1)}
    {@const title=slot?.id?collectionName(mod):label}
    {@const polarity=polarities[slot?.polarity] ?? 'Полярность неизвестна'}
    {@const symbol=slot?.polarity==='none'?'○':modPolarity(slot)?.glyph ?? '?'}
    {#if slot?.id}
      {@const item={...mod,game_ref:slot.id,rank:slot.rank,fusion_limit:mod?.max_rank}}
      {@const rarity=modFramePresentation(item).rarity}
      {@const pips=modFusionPips(item)}
      {@const glyph=modPolarity(item)?.glyph ?? '?'}
      {@const info=title+' · ранг '+slot.rank+' · '+labels[row.status]+' · '+polarity}
      <button class="slot" data-rarity={rarity} data-state={mismatch.includes(i)?'missing':row.status} aria-pressed={i===position}
        title={info} aria-label={label+' · '+info} onclick={()=>onselect(i)}>
        {@render mounting(i, symbol, polarity)}
        <span class="mod-face">
          <span class="surface">
            <span class="artwork">
              {#key slot.id}
                {#if catalogImage(item.image)}
                  <img src={catalogImage(item.image)} alt="" onerror={e=>e.currentTarget.hidden=true}/>
                {/if}
                <span class="fallback">◇</span>
              {/key}
            </span>
            <span class="copy">
              <span class="slot-name" class:long={title.length>12}>{title}</span>
              <span class="slot-state">{mismatch.includes(i)?'Несовместим':stateText(row,slot.rank)}</span>
            </span>
          </span>
          <span class="rim" aria-hidden="true"></span>
          <span class="rank" title="Целевой ранг">{slot.rank}/{mod?.max_rank ?? '?'}</span>
          <span class="cost" title="Эффективная ёмкость в слоте и полярность мода">{row.drain ?? '?'} {glyph}</span>
          <span class="pips" aria-hidden="true">
            {#each pips as filled}<i class:filled></i>{/each}
          </span>
        </span>
      </button>
    {:else}
      <button class="slot vacant" ondragover={e=>e.preventDefault()} ondrop={e=>onmoddrop(e,i)} aria-pressed={i===position} onclick={()=>onselect(i)}
        aria-label={title+' · свободно · '+polarity} title={'Выбери мод слева · '+polarity}>
        {@render mounting(i, symbol, polarity)}
        <span class="placeholder">
          <span class="plus">＋</span>
          <span>{title}</span>
          <span>{slot?.polarity?polarity:'Выбрать мод'}</span>
        </span>
      </button>
    {/if}
  {/each}
</div>

<style>
  .slots {
    display:grid;grid-template-columns:repeat(4,minmax(0,1fr));grid-template-rows:repeat(2,minmax(0,1fr));
    --gap:clamp(4px,1.1cqw,8px);
    min-height:0;min-width:0;flex:1;gap:var(--gap);padding:var(--gap);margin:0 -4px;
    background:linear-gradient(140deg,#334345,#101f22 34%,#182c2f 70%,#2f4242);
    border-radius:7px;box-shadow:inset 0 1px #b4b39b88,inset 0 -2px #030909,0 3px 6px #0007;
  }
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
  .copy {position:absolute;inset:51% 2% 5%;display:grid;grid-template-rows:1fr auto;
    align-items:center;text-shadow:0 1px 3px #000;background:linear-gradient(transparent,var(--shadow) 74%)}
  .slot-name {font-size:clamp(11px,11.3cqw,15px);line-height:1.16;font-weight:700;overflow-wrap:anywhere;
    max-height:2.32em;overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;text-wrap:balance}
  .slot-name.long {font-size:clamp(10.4px,10.2cqw,13px)}
  .slot-state {color:var(--dim);font-size:clamp(10.5px,10cqw,12px);white-space:nowrap;line-height:1.25;padding:0 0 3cqh}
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
  .pips {position:absolute;bottom:2.7%;inset-inline:26%;display:flex;justify-content:center;gap:1.3cqw}
  .pips i {width:4cqw;height:2.4cqw;max-height:4px;background:#34444d;border-radius:50%}
  .pips .filled {background:#d4ffff;box-shadow:0 0 3px 1px #56b5fa}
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
