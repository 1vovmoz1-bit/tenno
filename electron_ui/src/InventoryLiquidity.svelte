<script>
  let {clockNow,connected,onOpen}=$props();
  let result=$state.raw(null),loading=$state(false),error=$state('');
  const age=$derived(result?.oldest ? Math.max(0,Math.ceil(clockNow-result.oldest)) : 0);
  async function check(){
    if(loading)return;
    loading=true;result=null;error='';
    try{
      const answer=await window.tenno.call('inventory',{liquidity_only:true});
      if(!answer?.ok || !answer.data)throw Error(answer?.error||'Не удалось проверить спрос.');
      result=answer.data;
    }catch(e){error=e.message;}
    finally{loading=false;}
  }
</script>

<section class="demand" aria-label="Ликвидность по BUY">
  <header><h2>Спрос покупателей · BUY</h2>
    <button class="tt-action-link" disabled={!connected||loading} onclick={check}>{loading?'Проверяю…':'Проверить спрос'}</button>
  </header>
  <div role="status">
    {#if !connected}Войди в WFM для проверки своих ордеров.
    {:else if error}{error}
    {:else if result}
      {#if !result.total}Нет подтверждённых свободных позиций.
      {:else if !result.checked}Свежие предложения WFM недоступны.
      {:else if age>=result.ttl}Цены устарели. Проверь спрос ещё раз.
      {:else}
        <strong>{result.value.toLocaleString('ru-RU')} пл.</strong> · проверено {result.checked} из {result.total} свободных вариантов · до {age} с назад
        {#each result.top as item}
          <div><button class="tt-action-link" onclick={()=>onOpen(item)} title="Открыть этот вариант в режиме продажи">{item.name}{item.rank!=null?' · ранг '+item.rank:''}{item.charges!=null?' · заряды '+item.charges:''} × {item.quantity} — {item.value.toLocaleString('ru-RU')} пл. →</button></div>
        {:else}<div>Подходящих полных лотов нет.</div>{/each}
      {/if}
    {/if}
  </div>
  <small>Оценка по онлайн-заявкам с учётом лотов, резервов и комплектов. Выборка до 12 товаров, 40 покупателей и 600 шт. на вариант. Сумма не гарантирована.</small>
</section>
<style>
  .demand{margin-top:16px;border-top:1px solid #98835966;padding-top:12px;font-size:13px;line-height:1.55}
  strong{color:var(--tt-gold);font-size:16px}
  small{display:block;color:var(--tt-muted);margin-top:6px}
</style>
