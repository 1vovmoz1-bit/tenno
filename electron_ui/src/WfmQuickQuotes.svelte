<script>
  // Public read-only WFM orders. All amounts are per unit unless the batch
  // quantity is explicitly printed; never infer a completed sale from quotes.
  let {market=null,loading=false,error='',itemUrl=''}=$props();
  const sides=[
    {key:'sell_orders',label:'Продают онлайн'},
    {key:'buy_online_orders',label:'Покупают онлайн'}
  ];
</script>

<section class="wfm-quick-quotes" aria-label="Актуальные ордера Warframe Market">
  <div class="wfm-quick-head">
    <strong>Предложения WFM <small>за 1 шт.</small></strong>
    {#if itemUrl}<a href={itemUrl} target="_blank" rel="noopener noreferrer" title="Посмотреть предмет и предложения на Warframe Market">На WFM ↗</a>{/if}
  </div>
  {#if loading}
    <p class="wfm-quick-empty" aria-live="polite">Загружаем предложения WFM…</p>
  {:else if error}
    <p class="wfm-quick-empty" role="status">{error}</p>
  {:else if !market}
    <p class="wfm-quick-empty">Выбери предмет для сравнения с WFM.</p>
  {:else}
    {#each sides as side (side.key)}
      <div class="wfm-quick-side">
        <div class="wfm-quick-label">{side.label} <span>до 3 ордеров</span></div>
        {#each (market[side.key]||[]).slice(0,3) as order,i (i)}
          <div class="wfm-quick-row">
            <div class="wfm-quick-who">
              <span class="wfm-quick-player" title={order.name}>{i+1}. {order.name}</span>
              <small>{order.status==='ingame'||order.status==='in_game'?'В игре':'Онлайн'} · {order.quantity} шт.{order.per_trade>1?' · лот '+order.per_trade+' шт.':''}</small>
            </div>
            <strong class="wfm-quick-price">{order.unit_price} <span>пл.</span></strong>
          </div>
        {:else}
          <p class="wfm-quick-empty">Нет сопоставимых ордеров онлайн.</p>
        {/each}
      </div>
    {/each}
    <small class="wfm-quick-note">Цены объявлений за штуку, не завершённых сделок.</small>
  {/if}
</section>

<style>
.wfm-quick-quotes{min-width:0;display:flex;flex-direction:column;gap:9px;margin:10px 0;padding:10px;border:1px solid #4f604f;border-radius:7px;background:linear-gradient(140deg,#102632,#091b25);color:#e5ded0}
.wfm-quick-head{display:flex;align-items:center;justify-content:space-between;gap:8px;min-width:0}
.wfm-quick-head strong{font-size:12px;color:#ebc17c;letter-spacing:.035em}
.wfm-quick-head small{font-size:10px;font-weight:400;color:#9cafb7;letter-spacing:0}
.wfm-quick-head a{font-size:11px;font-weight:650;white-space:nowrap;color:#f0cb8e;text-decoration:underline}
.wfm-quick-side{display:flex;flex-direction:column;gap:4px;min-width:0}
.wfm-quick-label{display:flex;justify-content:space-between;gap:5px;color:#e5bb82;font-size:10px;font-weight:700;letter-spacing:.045em}
.wfm-quick-label span{font-size:9px;color:#829fae;font-weight:400;letter-spacing:0;white-space:nowrap}
.wfm-quick-row{display:flex;align-items:center;justify-content:space-between;gap:8px;min-width:0;padding:6px 8px;border:1px solid #304853;border-radius:4px;background:#132b37}
.wfm-quick-who{display:flex;flex-direction:column;gap:3px;min-width:0}
.wfm-quick-player{font-size:11px;font-weight:650;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wfm-quick-who small{color:#9bb6c1;font-size:9px;white-space:normal;overflow-wrap:anywhere}
.wfm-quick-price{flex-shrink:0;color:#f5cc89;font-variant-numeric:tabular-nums;font-size:15px}
.wfm-quick-price span{font-size:9px;font-weight:400;color:#b0c1c7}
.wfm-quick-empty{font-size:10px;color:#9bb2bd;margin:0;padding:4px 0}
.wfm-quick-note{font-size:9px;line-height:1.35;color:#92a8b4}
</style>

<style>
/* In the narrow inventory sidebar both quote sides share one compact row grid. */
:global(.ux-inventory-context-compact) .wfm-quick-quotes {
  display:grid;grid-template-columns:repeat(2,minmax(0,1fr));
  column-gap:6px;row-gap:5px;margin:5px 0;padding:7px;
}
:global(.ux-inventory-context-compact) .wfm-quick-head,
:global(.ux-inventory-context-compact) .wfm-quick-note,
:global(.ux-inventory-context-compact) .wfm-quick-quotes > .wfm-quick-empty {
  grid-column:1/-1;
}
:global(.ux-inventory-context-compact) .wfm-quick-side {gap:3px}
:global(.ux-inventory-context-compact) .wfm-quick-label {
  font-size:10px;letter-spacing:0;
}
:global(.ux-inventory-context-compact) .wfm-quick-label span {display:none}
:global(.ux-inventory-context-compact) .wfm-quick-row {
  min-height:31px;padding:3px 5px;gap:3px;
}
:global(.ux-inventory-context-compact) .wfm-quick-who {gap:1px}
:global(.ux-inventory-context-compact) .wfm-quick-player {font-size:10px}
:global(.ux-inventory-context-compact) .wfm-quick-who small {
  font-size:9px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
}
:global(.ux-inventory-context-compact) .wfm-quick-price {font-size:12px}
:global(.ux-inventory-context-compact) .wfm-quick-note {font-size:8px}
</style>
