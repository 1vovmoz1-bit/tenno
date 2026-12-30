<script>
  import {onMount} from 'svelte';
  import {gradeLabel} from './features/relic-planner-v2/planner.mjs';
  import {runeArt} from './relic-art.mjs';

  let {name}=$props();
  let tables=$state.raw([]), selected=$state(0), loading=$state(true);
  let now=$state(Date.now()/1000);
  const number=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:4});
  async function load(){
    loading=true;
    try{
      const reply=await window.gameGuide.relic(name);
      tables=reply?.ok ? reply.data.tables.filter(t=>t.rewards.length && gradeLabel(t.state)) : [];
    }catch{tables=[];}
    finally{loading=false;}
  }
  onMount(()=>{
    load();
    const timer=setInterval(()=>now=Date.now()/1000,1000);
    return ()=>clearInterval(timer);
  });
</script>

{#if loading}
  <p role="status">Загружаю таблицу наград…</p>
{:else if !tables.length}
  <p role="status">Нет доступной таблицы наград.</p>
  <button class="show-rewards" onclick={load}>Повторить</button>
{:else}
  <div class="rewards">
    <div class="head">
      {#if tables.length===1}
        <span class="fixed">{gradeLabel(tables[0].state)}</span>
      {:else}
        <select aria-label="Улучшение" bind:value={selected}>
        {#each tables as table,i (table.state)}
          <option value={i}>{gradeLabel(table.state)}</option>
        {/each}
        </select>
      {/if}
      <span>Шанс</span><span title="Цена продажи из кэша WFM">Цена, пл.</span>
    </div>
    {#each tables[selected].rewards as row,i (i)}
      <div class="reward">
        <span>{#if runeArt(row)}<img width="21" height="21" alt="" src={runeArt(row)}/>{/if}{row.name_ru || row.name_en}</span>
        <span>{Number.isFinite(row.chance)?number.format(row.chance)+'%':'—'}</span>
        <span class="quote">{#if Number.isFinite(row.price) && Number.isFinite(row.expires)}
          {now<row.expires?number.format(row.price):'Устарела'}
        {:else}—{/if}</span>
      </div>
    {/each}
  </div>
{/if}

<style>
  .rewards{font-size:13px;font-variant-numeric:tabular-nums}
  .rewards>div{display:grid;grid-template-columns:minmax(0,1fr) 65px 72px;text-align:right;align-items:center;min-height:25px;gap:4px}
  .head{color:var(--faint);font-size:12px}
  :global(#guide) .head select,.fixed{justify-self:start;max-width:100%;color:var(--gold);font-size:14px}
  .head option{background:#152831}
  .reward{border-top:1px solid var(--line);padding:1px 0}
  .reward span:first-child{display:flex;align-items:center;gap:5px;text-align:left;overflow-wrap:anywhere}
  img{flex:none}
  .quote{color:var(--jade)}
</style>
