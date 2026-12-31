<script>
  import BuildCard from './BuildCard.svelte';
  import {describeSlot,modEffects} from './details.mjs';
  import {fusion,quote} from './engine.mjs';
  import {collectionName} from '../collection-crafting/labels.mjs';
  import {popupPosition} from './mod-preview.mjs';
  let {preview,now,ttl}= $props();
  const {node,mod,rank,row,slot}=$derived(preview);
  // Slot and shelf each resolve and load their own thumbnail. Reuse that
  // live element rather than independently asking the image protocol again.
  const artwork=$derived(node?.querySelector('img') ?? null);
  const title=$derived(mod?collectionName(mod):'Мод вне каталога');
  const effects=$derived(modEffects(mod,rank));
  const facts=$derived(describeSlot(mod,slot??{id:mod?.id,rank},row));
  const training=$derived(mod?fusion(mod,0,rank):null);
  const market=$derived(mod?quote(mod,rank,now,ttl):null);
  const fmt=n=>n==null?'Нет данных':n.toLocaleString('ru-RU');
  let box=$state();
  $effect(()=>{
    if(!box || !node?.isConnected)return;
    const el=box, target=node;
    el.showPopover();
    const update=()=>{
      const r=el.getBoundingClientRect();
      const p=popupPosition(target.getBoundingClientRect(),r.width,r.height,innerWidth,innerHeight);
      el.style.left=p.left+'px';el.style.top=p.top+'px';
    };
    update(); const ro=new ResizeObserver(update);ro.observe(el);
    const previous=target.getAttribute('aria-describedby');
    target.setAttribute('aria-describedby',[previous,el.id].filter(Boolean).join(' '));
    return ()=>{ro.disconnect();if(previous)target.setAttribute('aria-describedby',previous);else target.removeAttribute('aria-describedby');};
  });
</script>
<div id="tenno-build-mod-preview" role="tooltip" popover="manual" bind:this={box} class="peek">
  {#if mod}<div class="portrait"><BuildCard {mod} {rank} {effects} {artwork}/></div>{/if}
  <div class="body">
    <small>{row?'МОД В СЛОТЕ':'БИБЛИОТЕКА МОДОВ'}</small><strong>{title}</strong>
    <div class="rank">Ранг {rank}/{mod?.max_rank ?? '?'}</div>
    {#each effects as line}<p>{line}</p>{:else}<p>Для этого ранга нет описания.</p>{/each}
    {#if row}<b class="reason">{row.invalidReason || facts.reason}</b>{/if}
    <dl><dt>В наличии</dt><dd>{facts.stock}{row?.ownedRank!=null?' · ранг '+row.ownedRank:''}</dd>
      <dt>Ёмкость</dt><dd>{fmt(facts.base)}{row?' → '+fmt(facts.effective):''}</dd>
      <dt>С нуля</dt><dd>{training?.endo!=null?fmt(training.endo)+' эндо · '+fmt(training.credits)+' кр.':'Нет данных'}</dd>
      {#if row?.ownedRank!=null && row.endo!=null}<dt>Для копии</dt><dd>{row.endo===0?'Уже готова':fmt(row.endo)+' эндо · '+fmt(row.credits)+' кр.'}</dd>{/if}
      <dt>Цена WFM</dt><dd>{market?.stale?'Устарела':market?.platinum==null?'Нет котировки':fmt(market.platinum)+' пл. · ранг '+market.purchaseRank}</dd>
    </dl>
  </div>
</div>
<style>
  .peek {position:fixed;inset:auto;margin:0;box-sizing:border-box;width:min(410px,calc(100vw - 14px));max-height:calc(100vh - 14px);
    border:1px solid #af9261;border-radius:4px;padding:11px;pointer-events:none;color:#dfebdf;background:linear-gradient(130deg,#263d3d,#102327 68%,#1d3030);box-shadow:0 12px 30px #040e12d6;
    font:12px/1.35 "Segoe UI",sans-serif;overflow:auto;scrollbar-width:thin}
  .peek:popover-open {display:flex;align-items:flex-start;gap:12px}
  .portrait {width:105px;height:191px;flex:none;container-type:size}
  .body {min-width:0;flex:1;overflow-wrap:anywhere}.body>small,.body>strong,.rank,.reason {display:block}
  .body>small {font-size:9px;letter-spacing:1.2px;color:#a6c4b8}.body>strong {color:#edd3a0;font-size:15px}.rank {color:#b0d7c6;margin-top:1px}
  p {margin:5px 0;white-space:pre-line}.reason {margin-top:5px;color:#d9bd8c}
  dl {display:grid;grid-template-columns:auto minmax(0,1fr);gap:3px 8px;margin:6px 0 0;padding-top:5px;border-top:1px solid #9a895a70;font-size:11px}
  dt {color:#adc3b7}dd {margin:0;text-align:right;font-variant-numeric:tabular-nums}
</style>
