<script>
  // WFM public offers. Prices below are per unit, never historical trades.
  let {market=null,loading=false,error='',itemUrl=''}=$props();
  const sides=[
    {key:'sell_orders',label:'SELL · продают'},
    {key:'buy_online_orders',label:'BUY · покупают'}
  ];
</script>

<section class="wfm-quick-quotes" aria-label="Предложения Warframe Market за штуку">
  <div class="wfm-quick-head">
    <strong>WFM <small>· цена за шт.</small></strong>
    {#if itemUrl}<a href={itemUrl} target="_blank" rel="noopener noreferrer" title="Открыть предмет и предложения на Warframe Market">Открыть WFM ↗</a>{/if}
  </div>
  {#if loading}
    <p class="wfm-quick-empty" aria-live="polite">Проверяем онлайн-ордера…</p>
  {:else if error}
    <p class="wfm-quick-empty" role="status">{error}</p>
  {:else if !market}
    <p class="wfm-quick-empty">Выбери предмет для сравнения.</p>
  {:else}
    <div class="wfm-quick-columns">
      {#each sides as side (side.key)}
        <div class="wfm-quick-side">
          <div class="wfm-quick-label">{side.label} <small>топ 3</small></div>
          {#each (market[side.key]||[]).slice(0,3) as order,i (i)}
            <div class="wfm-quick-row" title={`${order.name} · ${order.quantity} шт. · ${order.per_trade||1} за лот · ${order.status}`}>
              <span class="wfm-quick-player">{i+1}. {order.name}</span>
              <strong class="wfm-quick-price">{order.unit_price}<small> пл.</small><small class="wfm-quick-quantity">×{order.quantity}</small></strong>
            </div>
          {:else}
            <p class="wfm-quick-empty">Нет онлайн-ордеров</p>
          {/each}
        </div>
      {/each}
    </div>
    <small class="wfm-quick-note">Онлайн-заявки, не завершённые сделки. × — количество шт.; цена за 1 шт.</small>
  {/if}
</section>

<style>
.wfm-quick-quotes{min-width:0;display:flex;flex-direction:column;gap:5px;margin:6px 0;padding:7px 8px;border:1px solid #4f604f;border-radius:6px;background:linear-gradient(140deg,#102632,#091b25);color:#e5ded0}
.wfm-quick-head{display:flex;align-items:center;justify-content:space-between;gap:8px;min-width:0}
.wfm-quick-head strong{font-size:11px;color:#ebc17c;letter-spacing:.03em}
.wfm-quick-head small{font-size:9px;font-weight:400;color:#9cafb7}
.wfm-quick-head a{font-size:10px;font-weight:650;white-space:nowrap;color:#f0cb8e;text-decoration:underline}
.wfm-quick-columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px;min-width:0}
.wfm-quick-side{display:flex;flex-direction:column;gap:3px;min-width:0}
.wfm-quick-label{display:flex;justify-content:space-between;gap:3px;font-size:9px;font-weight:750;color:#e5bb82}
.wfm-quick-label small{font-size:8px;font-weight:450;color:#829fae;white-space:nowrap}
.wfm-quick-row{display:flex;align-items:center;justify-content:space-between;gap:4px;min-width:0;min-height:24px;padding:3px 5px;border:1px solid #304853;border-radius:4px;background:#132b37}
.wfm-quick-player{display:block;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:10px;font-weight:600}
.wfm-quick-price{flex:none;color:#f5cc89;font-variant-numeric:tabular-nums;font-size:12px;white-space:nowrap}
.wfm-quick-price small{font-size:8px;color:#a8bbc3;font-weight:450}
.wfm-quick-quantity{margin-left:3px}
.wfm-quick-empty{font-size:10px;color:#9bb2bd;margin:0;padding:4px 0;line-height:1.3;overflow-wrap:anywhere}
.wfm-quick-note{font-size:8.5px;line-height:1.25;color:#92a8b4}
</style>
