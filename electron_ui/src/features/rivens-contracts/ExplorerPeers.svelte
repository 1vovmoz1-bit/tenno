<script>
  import MarketRivens from './MarketRivens.svelte';
  import {exactSample,defaults,counts,comparable,validFilter} from './explorer.mjs';
  import {ageLabel} from './rivens.mjs';
  let {session,item,now,onManual}=$props();
  const moment=$derived(now);
  const offers=$derived(exactSample(item,session.offers,session.filter,moment));
  const ready=$derived(comparable(item));
  const visible=$derived([...offers.rows].sort((a,b)=>Number(session.pinned.includes(b.id))-Number(session.pinned.includes(a.id))));
  function togglePin(id){
    session.pinned=session.pinned.includes(id)?session.pinned.filter(k=>k!==id):[...session.pinned,id];
  }
</script>

<div class="line"><h2>Публичные аналоги</h2>
  {#if item.weapon}<button onclick={onManual}>+ Предложение</button>{/if}
</div>
<MarketRivens/>
{#if ready}
  <p>{item.weapon} · {item.family} · {counts(item)} · ранг {item.rank}. Сравниваются только одинаковые свойства, эффекты и единицы.</p>
  <div class="filters">
    <label>Давность, дней<input type="number" min="1" max="365" bind:value={session.filter.days}/></label>
    <label>Циклы ±<input type="number" min="0" bind:value={session.filter.cycles}/></label>
    <label>Свойства ± %<input type="number" min="0" max="100" bind:value={session.filter.deviation}/></label>
    <label>До, пл.<input type="number" min="1" placeholder="Без лимита" bind:value={session.filter.ceiling}/></label>
  </div>
  {#if !validFilter(session.filter)}<p role="alert">Укажи целые числа. Давность от 1 до 365 дней, разница свойств до 100%, циклы от нуля, цена от 1 пл. или пусто.</p>{/if}
  <div class="line">
    <button onclick={()=>session.filter=defaults()}>Сбросить фильтр</button>

  </div>
  <div class="line">
    <strong>Выборка · {offers.rows.length} из {session.offers.length}</strong>
    {#if offers.range}<b>{offers.range.join('–')} пл.</b>{:else}<span>Для диапазона нужны хотя бы 3 аналога</span>{/if}
  </div>
  <p>Цены объявлений. {#if offers.rows.length}Последнее обновление · {ageLabel(offers.rows[0].age)}.{/if}</p>
  {#each visible as peer (peer.id)}
    <div class="peer">
      <details>
        <summary>{peer.source==='wfm'?'WFM':'Вручную'} · {peer.price} пл. · {ageLabel(peer.age)} · {peer.id}</summary>
        <p>{peer.properties.join(' · ')}</p>
        <p>Циклы {peer.cycles} · {peer.differences.join(' · ')||'Различий нет'}</p>
      </details>
      <button aria-pressed={session.pinned.includes(peer.id)} onclick={()=>togglePin(peer.id)}>{session.pinned.includes(peer.id)?'Открепить':'Закрепить'}</button>
    </div>
  {/each}
{:else}
  <p>Для точного сравнения укажи оружие, тип, ранг, циклы, 2–3 разных бонуса и до одного штрафа с величинами.</p>
{/if}
{#if session.offers.length}
  <details><summary>Все предложения ({session.offers.length})</summary>
    {#each session.offers as o (o.source+':'+o.id)}
      <div class="line"><span>{o.source==='wfm'?'WFM':'Вручную'} · {o.id} · {o.weapon} · {o.price} пл. · {ageLabel(moment-o.updated)}</span>
        <button onclick={()=>session.offers=session.offers.filter(r=>r!==o)}>Убрать</button></div>
    {/each}
  </details>
{/if}

<style>
  .line,.peer{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
  .filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px}
  label,p{font:500 13px/1.5 var(--tt-ui);color:var(--tt-muted);margin:0}
  input{box-sizing:border-box;width:100%;margin-top:4px;min-width:0}
  h2{margin:0}
  b,strong{color:var(--tt-gold)}
  details{padding:9px 0 0;border-top:1px solid var(--tt-line);font-size:14px;min-width:0;flex:1}
  summary{cursor:pointer;color:var(--tt-heading)}
  details p,details .line{margin-top:7px}
</style>
