<script>
  import {onMount} from 'svelte';
  const api=window.tradeDesk;
  const labels={waiting:'Ожидает',done:'Выполнено',cancelled:'Отменено'};
  const replies=['Сейчас приглашу','Минуту, я на миссии','Сколько штук нужно?','Уже продано'];
  const time=stamp=>new Date(stamp*1000).toLocaleTimeString('ru-RU');
  const variant=row=>[row.rank!=null?'Ранг '+row.rank:'',row.subtype,
    row.charges!=null?'Заряды '+row.charges:''].filter(Boolean).join(' · ') || '—';
  let rows=$state([]),id=$state(null),check=$state(null),note=$state(''),busy=$state(false);
  let current=$derived(rows.find(row=>row.id===id));
  let waiting=$derived(rows.filter(r=>r.status==='waiting').length);
  let revision=0;
  let loaded=$state(false);

  async function load(next=id){
    const token=++revision;
    id=next;
    check=null;
    try{
      const data=await api.view(next);
      if(token!==revision)return;
      ({rows,id,check}=data);
      loaded=true;
      note='';
    }catch{
      if(token===revision)note='Не удалось проверить обращение. Повтори попытку.';
    }
  }
  async function change(status){
    const target=id;
    busy=true;
    try{
      await api.status(target,status);
      await load();
    }catch{note='Не удалось сохранить статус обращения.';}
    finally{busy=false;}
  }
  async function copy(text){
    try{
      await api.copy(text);
      note='Скопировано в буфер';
    }catch{note='Буфер обмена недоступен';}
  }
  onMount(()=>{
    const off=api.onChange(()=>load());
    void load();
    return off;
  });
</script>

<svelte:window onkeydown={e=>{if(e.key==='Escape'){e.preventDefault();api.close();}}}/>
<div id="guide">
  <main class="desk">
    <header>
      <div class="identity"><i class="regalia"></i>
        <div><small>Tenno Trade <i></i> Warframe Market</small><h1 class="archive">Торговый стол</h1></div>
      </div>
      <button class="close" onclick={()=>api.close()}>Закрыть <kbd>Esc</kbd></button>
    </header>
    <div class="columns">
      <section class="matches">
        <h2 class="section-title">Входящие <span>Ждут ответа · {waiting}</span></h2>
        <div class="inbox">
          {#each rows as row (row.id)}
            <button aria-pressed={id===row.id} onclick={()=>load(row.id)}>
              <strong>{row.sender}</strong><time>{time(row.stamp)}</time>
              <span>{row.item||'Товар неизвестен'}</span>
              <small class={row.status}>{labels[row.status]}</small>
            </button>
          {:else}
            <p class="blank">{loaded?'Обращений пока нет':'Загружаю обращения…'}</p>
          {/each}
        </div>
      </section>
      <section class="sheet">
        {#if current}
          <div class="buyer"><strong>{current.sender}</strong><time>{time(current.stamp)}</time></div>
          <h2>{current.item||'Товар неизвестен'}</h2>
          <dl>
            <div><dt>Вариант</dt><dd>{variant(current)}</dd></div>
            <div><dt>Цена за шт.</dt><dd>{current.price ? current.price+' пл.' : '—'}</dd></div>
            <div><dt>Запрос</dt><dd>{current.quantity ? current.quantity+' шт.' : '—'}</dd></div>
            <div><dt>Свободно</dt><dd>{check?.available!=null ? check.available+' шт.' : '—'}</dd></div>
          </dl>
          <p class="result" class:verified={check?.matched}>
            {#if check?.matched}Ордер совпадает · {check.lot_price} пл. за {check.lot} шт. · в ордере {check.listed} шт.
            {:else if check}{check.reason}
            {:else}{note||'Сверяю с ордерами…'}{/if}
          </p>
          <div class="actions">
            <h3>Скопировать ответ</h3>
            <div class="replies">
              {#each replies as text}<button onclick={()=>copy(text)}>{text}</button>{/each}
            </div>
            <h3>Статус обращения</h3>
            <div class="states">
              {#each Object.entries(labels) as [key,label]}
                <button class={key} aria-pressed={current.status===key} disabled={busy} onclick={()=>change(key)}>{label}</button>
              {/each}
            </div>
          </div>
        {:else}
          <p class="blank">{note||'Здесь появятся запросы из игрового чата с меткой (warframe.market).'}</p>
        {/if}
      </section>
    </div>
    <footer><span role="status">{note||'Ответы копируются в буфер. Отправка вручную.'}</span>
      <button title="По последнему загруженному списку своих ордеров" onclick={()=>load()}>Сверить ещё раз</button></footer>
  </main>
</div>
