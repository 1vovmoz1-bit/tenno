<script>
  // Public read-only WFM orders. All amounts are per unit unless the batch
  // quantity is explicitly printed; never infer a completed sale from quotes.
  let {market=null,loading=false,error='',platinumIcon}=$props();
  const sides=[
    {key:'sell_orders',label:'Продавцы'},
    {key:'buy_online_orders',label:'Покупатели'}
  ];
</script>

<section class="wfm-quick-quotes" aria-label="Онлайн-ордера Warframe Market, цена за штуку">
  {#if loading}
    <p class="wfm-quick-empty" aria-live="polite">Загрузка цен…</p>
  {:else if error}
    <p class="wfm-quick-empty" role="status">{error}</p>
  {:else if !market}
    <p class="wfm-quick-empty">Выбери предмет для сравнения с WFM.</p>
  {:else}
    {#each sides as side (side.key)}
      <div class="wfm-quick-side">
        <div class="wfm-quick-label">{side.label}</div>
        {#each (market[side.key]||[]).slice(0,3) as order,i (i)}
          <div class="wfm-quick-row">
            <div class="wfm-quick-who">
              <span class="wfm-quick-player" title={order.name}>{order.name}</span>
              <small>{order.status==='ingame'||order.status==='in_game'?'В игре':'Онлайн'} · {order.quantity} шт.{order.per_trade>1?' · лот '+order.per_trade+' шт.':''}</small>
            </div>
            <strong class="wfm-quick-price"><img src={platinumIcon} alt="Платина"/>{order.unit_price}</strong>
          </div>
        {:else}
          <p class="wfm-quick-empty">Нет заявок</p>
        {/each}
      </div>
    {/each}
  {/if}
</section>

<style>
.wfm-quick-quotes{min-width:0;display:grid;gap:12px;margin:10px 0;padding:12px;border:1px solid #42595d;border-radius:4px;background:#0a1c24;color:#e5ded0;font-family:"Manrope","Segoe UI",sans-serif}
.wfm-quick-side{display:flex;flex-direction:column;min-width:0}
.wfm-quick-label{font-size:13px;font-weight:650;color:#f1ce91;padding:0 0 4px}
.wfm-quick-row{display:flex;align-items:center;justify-content:space-between;gap:6px;min-width:0;padding:6px 0;border-top:1px solid #34495299}
.wfm-quick-who{display:flex;flex-direction:column;gap:2px;min-width:0}
.wfm-quick-player{font-size:13px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wfm-quick-who small{color:#acc1ca;font-size:11px;line-height:1.35;overflow-wrap:anywhere}
.wfm-quick-price{display:inline-flex;align-items:center;gap:4px;flex-shrink:0;color:#f5cc89;font-variant-numeric:tabular-nums;font-size:16px}
.wfm-quick-price img{width:16px;height:16px;object-fit:contain}
:global(.tenno-item-dialog-data) .wfm-quick-quotes{grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
:global(.tenno-item-dialog-data) .wfm-quick-empty{grid-column:1/-1}
:global(.tenno-item-dialog-data) .wfm-quick-player{font-size:14px}
:global(.tenno-item-dialog-data) .wfm-quick-who small{font-size:12px}
:global(.tenno-item-dialog-data) .wfm-quick-price{font-size:17px}
:global(.tenno-item-dialog-data) .wfm-quick-label{font-size:14px}
.wfm-quick-empty{font-size:12px;color:#a8bec8;margin:0;padding:6px 0}
:global(.ux-inventory-context-compact) .wfm-quick-quotes{grid-template-columns:repeat(2,minmax(0,1fr))}
:global(.ux-inventory-context-compact) .wfm-quick-quotes > .wfm-quick-empty{grid-column:1/-1}
@media (max-height:740px){
  .wfm-quick-row{padding:3px 0}
  .wfm-quick-who{gap:0}
  .wfm-quick-player{font-size:12px}
}
</style>
