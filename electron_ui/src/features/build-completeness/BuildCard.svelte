<script>
  import {specialBase} from './engine.mjs';
  import {previewArtwork} from './mod-preview.mjs';
  import {collectionName} from '../collection-crafting/labels.mjs';
  import {modCapacityDrain, modCardTheme, modFramePresentation, modFrameTypeLabel, modPolarity} from '../../mod-card-theme.mjs';
  import RankPips from './RankPips.svelte';

  let {mod,rank,effects,artwork}=$props();
  const item=$derived({...mod,game_ref:mod?.id,rank,fusion_limit:mod?.max_rank});
  const frame=$derived(modFramePresentation(item));
  const polarity=$derived(modPolarity(item));
  const title=$derived(collectionName(item));
</script>

<div class="miniature" aria-label="Выбранный мод">
  <div class="tenno-item-dialog">
    <div class="tenno-mod-card" data-mod-theme={modCardTheme(item)}
      data-mod-frame={frame.layout} data-mod-family={frame.family}
      data-mod-rarity={frame.rarity} data-mod-top={frame.top}
      data-mod-rank-stage={rank>0 && rank===item.fusion_limit?'max':rank?'ranked':'base'}>
      <div class="tenno-mod-rank">
        <span class="tenno-mod-polarity">{polarity?.glyph ?? '?'}</span>
        <span class="tenno-mod-drain" title="Базовая ёмкость мода на целевом ранге">{specialBase(item,rank)!=null ? -specialBase(item,rank) : item.base_drain===0 ? rank : modCapacityDrain(item) ?? '?'}</span>
      </div>
      <div class="tenno-mod-image">
        {#key artwork}<canvas use:previewArtwork={artwork} aria-hidden="true" hidden></canvas>{/key}
        <span aria-hidden="true">◇</span>
      </div>
      <div class="tenno-mod-crest" aria-hidden="true"></div>
      <div class="tenno-mod-copy">
        <div class="tenno-mod-name" class:tenno-mod-long-name={title.length>26}>{title}</div>
        <div class="tenno-mod-stats">
          <div class="tenno-mod-stats-line target">Ранг {rank}/{item.fusion_limit ?? '?'}</div>
          {#if effects[0]?.length<=60}<div class="tenno-mod-stats-line">{effects[0]}</div>{/if}
        </div>
      </div>
      <div class="tenno-mod-type">{modFrameTypeLabel(item)}</div>
      <div class="pips"><RankPips {rank} limit={item.fusion_limit}/></div>
    </div>
  </div>
</div>

<style>
  .miniature {position:relative;width:100%;height:100%}
  .miniature .tenno-item-dialog {position:absolute;inset:50% auto auto 50%;transform-origin:center;
    transform:translate(-50%,-50%) scale(.44);
    transform:translate(-50%,-50%) scale(min(1,calc(100cqh / 418px),calc(100cqw / 232px)));
    width:232px;height:418px;max-height:none;max-width:none;overflow:visible;padding:0;border:0;background:none;animation:none;box-shadow:none}
  .tenno-mod-image canvas {position:absolute;inset:0;width:100%;height:100%;object-fit:cover;
    object-position:50% var(--art-pos,35%);pointer-events:none}
  .tenno-mod-image :global(canvas[hidden]) {display:none!important}
  .tenno-mod-image :global(canvas:not([hidden]) + span) {display:none!important}
  .target {font-weight:700;font-variant-numeric:tabular-nums;color:#b8f5ff}
  .pips {position:absolute;z-index:4;bottom:5px;inset-inline:15%;height:13px}
  [data-mod-frame=duo] .pips {bottom:10px}
  /* The frame is scaled as a unit. Keep its three short lines legible. */
  @container (max-height:270px) {
    .miniature .tenno-mod-card[data-mod-frame="reference"] .tenno-mod-stats {
      font-size:21px;line-height:1.16;font-weight:600;
    }
    .miniature .tenno-mod-card[data-mod-frame="reference"] .tenno-mod-name:not(.tenno-mod-long-name) {
      font-size:21px;
    }
  }
</style>
