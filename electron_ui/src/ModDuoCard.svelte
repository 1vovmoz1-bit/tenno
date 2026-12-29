<script>
  import {fitModDescription} from './mod-description-fit.mjs';
  import {modCardTheme,modFrameTypeLabel,modRequiemCharges,modRequiemRune,modRequiemCouplets,modRivenState} from './mod-card-theme.mjs';

  let {item,title,image,lines,version,presentation,fusion,rankFallback,rankStage,polarity,drain}=$props();
  let requiem=$derived(presentation.family==='requiem');
  let charges=$derived(modRequiemCharges(item));
  let rune=$derived(modRequiemRune(item)||image);
  let couplets=$derived(modRequiemCouplets(lines));
  let rivenState=$derived(modRivenState(item));
</script>

<div class="tenno-mod-card tenno-duo-card" data-mod-frame="duo" data-mod-family={presentation.family}
  data-mod-theme={modCardTheme(item)} data-mod-rarity={presentation.rarity} data-mod-top={presentation.top}
  data-mod-rank-stage={requiem?undefined:rankStage} data-charge-state={requiem?(charges===null?'unknown':'known'):undefined}
  data-riven-state={requiem?undefined:rivenState}>
  {#if requiem}
    <div class="tenno-duo-rune">
      {#if rune}{#key rune}<img src={rune} alt={title} onerror={e=>e.currentTarget.hidden=true}/>{/key}{/if}
    </div>
    <div class="tenno-mod-name" class:tenno-mod-long-name={title.length>18} title={title}>{title}</div>
    <div class="tenno-mod-stats tenno-duo-poem" data-couplets={couplets.length} title={lines.join('\n')} aria-label="Описание мода">
      {#each couplets as couplet,i (i)}
        <div class="tenno-duo-couplet" use:fitModDescription={version+':'+i}>
          {#each couplet as line,j (j)}<div class="tenno-mod-stats-line">{line}</div>{/each}
        </div>
      {/each}
    </div>
    {#if charges!==null}
      <div class="tenno-duo-charges" role="img" aria-label={`Заряды Реквиема: ${charges} из 3`}>
        {#each [0,1,2] as i (i)}<span class:filled={i<charges} aria-hidden="true"></span>{/each}
      </div>
    {:else}
      <span class="tenno-duo-charge-unknown">Заряды не определены</span>
    {/if}
    <div class="tenno-mod-type">ПАРАЗОН</div>
  {:else}
    <div class="tenno-duo-art">
      {#if image}{#key image}<img src={image} alt={title} onerror={e=>e.currentTarget.hidden=true}/>{/key}{/if}
    </div>
    {#if rivenState==='veiled'}
      <span class="tenno-duo-question" role="img" aria-label="Скрытый мод Разлома">???</span>
    {:else if drain!==null || polarity}
      <div class="tenno-duo-capacity">
        {#if drain!==null}<span class="tenno-mod-drain" title="Затраты вместимости без учёта полярности слота">{drain}</span>{/if}
        {#if polarity}<span class="tenno-mod-polarity" role="img" aria-label={`Полярность: ${polarity.name}`} title={`Полярность: ${polarity.name}`}>{polarity.glyph}</span>{/if}
      </div>
    {/if}
    <div class="tenno-mod-copy">
      <div class="tenno-mod-name" class:tenno-mod-long-name={title.length>22} title={title}>{title}</div>
      <div class="tenno-mod-stats" use:fitModDescription={version} title={lines.join('\n')} aria-label="Описание мода">
        {#each lines as line,i (i)}<div class="tenno-mod-stats-line">{line}</div>{/each}
      </div>
    </div>
    <div class="tenno-mod-type">{modFrameTypeLabel(item)}</div>
    {#if fusion.length}
      <div class="tenno-mod-fusion" data-verified="true" aria-label={`Ранг модификации ${item.rank} из ${item.fusion_limit}`}>
        {#each fusion as filled,i (i)}<span class:filled aria-hidden="true">◆</span>{/each}
      </div>
    {:else if rankFallback.length}
      <div class="tenno-mod-fusion" data-verified="false" aria-label={`Ранг модификации ${item.rank}, предел прокачки неизвестен`}>
        {#each rankFallback as filled,i (i)}<span class:filled aria-hidden="true">◆</span>{/each}
      </div>
    {/if}
  {/if}
</div>
