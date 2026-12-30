<script>
  import {specialBase} from './engine.mjs';
  import {catalogImage} from '../../catalog-search.mjs';
  import {collectionName} from '../collection-crafting/labels.mjs';
  import {modCapacityDrain, modCardTheme, modFramePresentation, modFrameTypeLabel,
          modFusionPips, modPolarity} from '../../mod-card-theme.mjs';

  let {mod,rank,result,label}=$props();
  const item=$derived({...mod,game_ref:mod.id,rank,fusion_limit:mod.max_rank});
  const frame=$derived(modFramePresentation(item));
  const fusion=$derived(modFusionPips(item));
  const polarity=$derived(modPolarity(item));
  const title=$derived(collectionName(item));
</script>

<div class="miniature" aria-label="Выбранный мод">
  <div class="tenno-item-dialog">
    <div class="tenno-mod-card" data-mod-theme={modCardTheme(item)}
      data-mod-frame={frame.layout} data-mod-family={frame.family}
      data-mod-rarity={frame.rarity} data-mod-top={frame.top}
      data-mod-rank-stage={fusion.length && fusion.every(Boolean)?'max':rank?'ranked':'base'}>
      <div class="tenno-mod-rank">
        <span class="tenno-mod-polarity">{polarity?.glyph ?? '?'}</span>
        <span class="tenno-mod-rank-value">РАНГ {rank}</span>
        <span class="tenno-mod-drain" title="Базовая ёмкость мода на целевом ранге">{specialBase(item,rank)!=null ? -specialBase(item,rank) : item.base_drain===0 ? rank : modCapacityDrain(item) ?? '?'}</span>
      </div>
      <div class="tenno-mod-image">
        <span aria-hidden="true">◇</span>
        {#key item.id}
          {#if catalogImage(item.image)}
            <img src={catalogImage(item.image)} alt={title} onerror={e=>e.currentTarget.hidden=true}/>
          {/if}
        {/key}
      </div>
      <div class="tenno-mod-crest" aria-hidden="true"></div>
      <div class="tenno-mod-copy">
        <div class="tenno-mod-name" class:tenno-mod-long-name={title.length>26}>{title}</div>
        <div class="tenno-mod-stats">
          <div class="tenno-mod-stats-line">{label}</div>
          <div class="tenno-mod-stats-line">Ранг {rank} из {mod.max_rank ?? '?'}</div>
          {#if result.ownedRank != null && result.ownedRank !== rank}
            <div class="tenno-mod-stats-line">Сейчас ранг {result.ownedRank}</div>
          {/if}
        </div>
      </div>
      <div class="tenno-mod-type">{modFrameTypeLabel(item)}</div>
      {#if fusion.length}
        <div class="tenno-mod-fusion" data-verified="true">
          {#each fusion as filled}<span class:filled aria-hidden="true">◆</span>{/each}
        </div>
      {/if}
    </div>
  </div>
</div>

<style>
  .miniature {position:relative;width:100%;height:100%}
  .miniature .tenno-item-dialog {position:absolute;inset:50% auto auto 50%;transform-origin:center;
    transform:translate(-50%,-50%) scale(.44);
    transform:translate(-50%,-50%) scale(min(1,calc(100cqh / 418px),calc(100cqw / 232px)));
    width:232px;height:418px;max-height:none;max-width:none;overflow:visible;padding:0;border:0;background:none;animation:none;box-shadow:none}
  /* The 232 × 418 frame is scaled as a unit. Keep its three short lines legible. */
  @container (max-height:270px) {
    .miniature .tenno-mod-card[data-mod-frame="reference"] .tenno-mod-stats {
      font-size:21px;line-height:1.16;font-weight:600;
    }
    .miniature .tenno-mod-card[data-mod-frame="reference"] .tenno-mod-name:not(.tenno-mod-long-name) {
      font-size:21px;
    }
  }
</style>
