<script>
  import {onMount,tick} from 'svelte';
  import './desk-order-create.css';
  import DeskOrderCreate from './DeskOrderCreate.svelte';
  import {exactOrder} from './desk-order-draft.mjs';
  const api=window.tradeDesk;
  const labels={waiting:'Ожидает',done:'Готово',cancelled:'Отмена'};
  const defaults={
    RU:['Сейчас приглашу','Подожди минуту','На миссии','Уже продано','Сколько штук нужно?','Другая цена'],
    EN:["I'll invite you now","Give me a minute","In a mission","Already sold","How many do you need?","Different price"]
  };
  const key='tenno.desk.replies.14';
  function templates(){
    try{
      const data=JSON.parse(localStorage.getItem(key));
      if(Object.keys(defaults).every(l=>data[l].length===6 && data[l].every(v=>typeof v==='string' && v.trim())))return data;
    }catch{}
    return structuredClone(defaults);
  }
  const name=o=>o?.name_ru||o?.display_name||o?.name_en||'Неизвестный предмет';
  const variant=o=>[o.rank!=null?'Ранг '+o.rank:'',o.subtype_label||o.subtype,
    o.charges!=null?'Заряды '+o.charges:'',o.amberStars!=null?'Янтарные '+o.amberStars:'',
    o.cyanStars!=null?'Голубые '+o.cyanStars:''].filter(Boolean).join(' · ');
  const side=o=>o.type==='sell'?'Продажа':'Покупка';
  let data=$state.raw({rows:[],orders:[],candidates:[]}),note=$state(''),busy=$state(false);
  let current=$derived(data.rows.find(r=>r.id===data.id)),order=$derived(data.orders.find(o=>o.id===data.selected));
  let now=$state(Date.now()),settings=$state(false),lang=$state('RU'),replies=$state(templates());
  let audio=$state({mode:'both',volume:100,custom:false,filename:''});
  let search=$state(''),browse=$state(false),qty=$state(1),total=$state(),review=$state.raw(null);
  let editPrice=$state(0),editing=$state(false),creating=$state(false),draftLock=$state(false),draftWhispers=$state(0),composer=$state(null),createButton=$state(null);
  const recoveryKey='tenno.desk.create.pending.v1';
  let needsCheck=$state(false),toastVisible=$state(false),orderHeading=$state(null),toastTimer;
  function clearToast(){clearTimeout(toastTimer);toastVisible=false;}
  function showToast(){clearToast();toastVisible=true;toastTimer=setTimeout(clearToast,2400);}
  function pendingCreate(value){
    if(value)localStorage.setItem(recoveryKey,'1');
    else{try{localStorage.removeItem(recoveryKey);}catch{}}
    needsCheck=value;
  }
  async function refreshed(){
    await api.refresh();
    const reconciled=await load(needsCheck?null:data.id,needsCheck?'':data.selected,needsCheck||!current);
    if(!reconciled)return;
    if(needsCheck){
      if(reconciled.connected!==true||!Array.isArray(reconciled.orders))throw Error('Не удалось сверить ордера. Войди в WFM.');
      pendingCreate(false);
    }
    note='Ордера обновлены';
  }
  function newOrder(){
    if(busy||loading||draftLock||needsCheck)return;
    clearToast();review=null;editing=false;note='';draftWhispers=0;creating=true;
  }
  async function leaveDraft(){
    const incoming=draftWhispers;
    creating=false;draftLock=false;draftWhispers=0;
    await load(incoming?null:data.id,incoming?'':data.selected,!incoming&&!current);
    await tick();createButton?.focus();
  }
  async function openOrderList(outcome,manualRefresh=false){
    // Confirm already reconciled the write. Only a separate, explicit list check fetches again.
    if(manualRefresh)await api.refresh();
    const read=async id=>{
      const view=await api.view(null,id,true);
      if(!Array.isArray(view?.orders)||view.connected!==true)throw Error('Не удалось сверить ордера. Войди в WFM в основном приложении.');
      return view;
    };
    let id=outcome.verified?outcome.id:'',next=await read(id);
    if(outcome.verified){
      if(!id){id=exactOrder(next.orders,outcome.request);if(id)next=await read(id);}
      if(!id||next.selected!==id||!next.orders.some(o=>o.id===id&&o.visible===true))
        throw Error('В списке пока нет однозначно подтверждённого видимого ордера.');
    }
    pendingCreate(false);revision++;data=next;review=null;editing=false;search='';browse=!next.selected;
    qty=order?.perTrade||1;total=expected;creating=false;draftLock=false;draftWhispers=0;
    note=outcome.verified?'':'Ордера обновлены. Сверь список: запрос не повторялся.';
    if(outcome.verified){showToast();await tick();orderHeading?.focus({preventScroll:true});}
  }
  let lot=$derived(order?.perTrade||1),expected=$derived(order && qty/lot*order.platinum);
  let choices=$derived(data.orders.filter(o=>browse?
    [o.name_en,o.name_ru,o.display_name,o.id,o.market_slug,variant(o)].join(' ').toLowerCase().includes(search.trim().toLowerCase()):
    data.candidates.includes(o.id)));
  let revision=0,pending='',pendingId=null,loading=$state(false);
  const error=e=>String(e.message||e).split('Error: ').at(-1);
  function elapsed(stamp){
    const sec=Math.max(0,Math.floor(now/1000-stamp));
    return Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0');
  }
  async function load(id=null,oid='',manual=false){
    const token=++revision;
    review=null;note='';loading=true;
    try{
      const next=await api.view(id,oid,manual);
      if(token!==revision)return;
      editing=false;data=next;
      browse=!current&&!order&&!id;
      search='';
      qty=current?.exchanged||current?.quantity||lot;
      total=current?.actual_total??expected;
      return next;
    }catch(e){if(token===revision)note=error(e);}
    finally{if(token===revision)loading=false;}
  }
  function changed(event,id){
    if(creating){if(event==='wfm_whisper')draftWhispers++;composer?.changed(event);return;}
    if(busy){if(!pending||event==='wfm_whisper'){pending=event;pendingId=id;}return;}
    if(event==='wfm_whisper')void load(id);
    else if(event==='game_trade'&&current)void load(data.id);
    else void load(data.id,data.selected,!current);
  }
  async function run(fn){
    if(busy)return;
    busy=true;note='';
    try{await fn();}catch(e){note=error(e);}
    finally{
      busy=false;
      if(pending){
        const msg=note,ev=pending,id=pendingId;pending='';pendingId=null;
        await load(ev==='wfm_whisper'?id:data.id,ev==='wfm_whisper'?'':data.selected,ev!=='wfm_whisper'&&!current);
        note=msg;
      }
    }
  }
  function preview(action){
    const request={action,id:order.id,quantity:qty,platinum:action==='update'?editPrice:order.platinum,expected:order,
      actual_total:total,inquiry:current?.id,exchange:current?.exchange};
    run(async()=>{review={...await api.preview(request),action};});
  }
  function confirm(){
    const ticket=review.ticket;
    review=null;
    run(async()=>{
      const result=await api.confirm(ticket);
      if(!pending)await load(data.id,data.selected,!current);
      note=result.message;
    });
  }
  function copy(text){
    run(async()=>{await api.copy(text);note='Скопировано в буфер';});
  }
  function reply(text){
    const values={name:current.sender,item:(lang==='EN'?order?.name_en:order?.name_ru)||current.item||'?',qty:current.quantity||qty||'?'};
    copy('/w '+current.sender+' '+text.replace(/\{(name|item|qty)\}/g,(_,k)=>values[k]));
  }
  function sound(action){
    run(async()=>{
      if(action==='save'&&Object.values(replies).flat().some(x=>!x.trim()))throw Error('Заполни все шаблоны.');
      const result=await api.audio({action,...$state.snapshot(audio)});
      if(action==='get')audio=result;
      if(action==='choose'&&result.filename){audio.filename=result.filename;audio.custom=result.custom;}
      if(action==='save'){localStorage.setItem(key,JSON.stringify(replies));settings=false;note='Настройки сохранены';}
      if(action==='preview')note='Звук воспроизведён';
    });
  }
  function toggle(){
    review=null;settings=!settings;replies=templates();note='';
    if(settings)sound('get');
  }
  onMount(()=>{
    try{needsCheck=localStorage.getItem(recoveryKey)==='1';}catch{}
    const off=api.onChange(changed),timer=setInterval(()=>now=Date.now(),1000);
    void load();
    return ()=>{off();clearInterval(timer);clearToast();};
  });
</script>
<svelte:window onkeydown={e=>{if(e.key==='Escape'){e.preventDefault();if(creating)composer?.back();else if(settings)toggle();else if(review)review=null;else api.close();}}}/>
<div id="guide">
 <main class="desk">
  <header>
    <div class="identity" title="Перетащите за шапку, чтобы переместить окно"><i class="regalia"></i>
      <div><small>Tenno Trade <i></i> Warframe Market</small><h1 class="archive">{creating?'Новый ордер':'Торговый стол'}</h1></div>
    </div>
    <div class="tools">
     {#if creating}<button disabled={draftLock} onclick={()=>composer?.back()}>Назад <kbd>Esc</kbd></button>
     {:else}
      {#if !settings}<button class="desk-new" bind:this={createButton} disabled={busy||loading||needsCheck} onclick={newOrder}>＋ Новый ордер</button>{/if}
      <button disabled={busy} onclick={toggle}>{settings?'Назад':'Звук и ответы'}</button>
     {/if}
    <button class="close" disabled={draftLock} onclick={()=>api.close()}>Закрыть {#if !creating}<kbd>Esc</kbd>{/if}</button></div>
  </header>
  {#if creating}
   <DeskOrderCreate bind:this={composer} {api} connected={data.connected===true} {now} onexit={leaveDraft} onorders={openOrderList} onlock={value=>draftLock=value} onpending={pendingCreate}/>
  {:else if settings}
   <div class="preferences actions">
    <section class="sheet">
      <h2>Оповещения</h2>
      <select aria-label="Режим уведомлений" bind:value={audio.mode}>
        <option value="both">Звук + уведомление</option><option value="sound">Только звук</option>
        <option value="banner">Только уведомление</option><option value="off">Выключено</option>
      </select>
      <select aria-label="Источник звука" bind:value={audio.custom}>
        <option value={false}>Встроенный звук</option>
        {#if audio.filename}<option value={true}>{audio.filename}</option>{/if}
      </select>
      <button disabled={busy} onclick={()=>sound('choose')}>Выбрать локальный WAV</button>
      <label>Громкость · {audio.volume} %<input type="range" min="0" max="100" bind:value={audio.volume}/></label>
      <button disabled={busy} onclick={()=>sound('preview')}>Прослушать</button>
    </section>
    <section class="sheet">
      <div class="line"><h2>Шаблоны ответов</h2><button onclick={()=>lang=lang==='RU'?'EN':'RU'}>{lang}</button></div>
      <small>{'{name} — игрок · {item} — предмет · {qty} — количество'}</small>
      {#each defaults[lang] as label,i}
        <input aria-label={label} maxlength="130" bind:value={replies[lang][i]}/>
      {/each}
      <div class="line"><button onclick={()=>replies[lang]=[...defaults[lang]]}>Сбросить {lang}</button>
        <button class="primary" disabled={busy} onclick={()=>sound('save')}>Сохранить</button></div>
    </section>
   </div>
  {:else}
   <div class="columns" inert={busy||loading}>
    <section class="matches">
      <h2 class="section-title">Очередь <span>Ждут · {data.rows.filter(r=>r.status==='waiting').length}</span></h2>
      <div class="inbox">
        {#each data.rows as row (row.id)}
          <button aria-pressed={data.id===row.id} onclick={()=>load(row.id)}>
            <strong>{row.sender}</strong><time>{row.status==='waiting'?elapsed(row.stamp):''}</time>
            <span title={row.item}>{row.item||'Товар неизвестен'}</span>
            <small class={row.status}>{labels[row.status]}</small>
          </button>
        {:else}<p class="blank">Нет обращений</p>{/each}
      </div>
      <button class="all" onclick={()=>load(null,'',true)}>Мои ордера · {data.orders.length}</button>
    </section>
    <section class="sheet">
      {#if browse}
        <input type="search" placeholder="Поиск по ордерам · RU / EN" aria-label="Поиск по ордерам" bind:value={search}/>
      {:else if current}
        <div class="line buyer"><strong>{current.sender}</strong><button onclick={()=>copy('/invite '+current.sender)}>Пригласить</button></div>
        <div class="whisper" title={current.item}>{current.quantity?current.quantity+' шт.':'Уточни количество'} · {current.price?current.price+' пл./шт.':'Цена не указана'} {variant(current)?' · '+variant(current):''}</div>
      {/if}
      {#if !order && current?.closed}
        <h2>{current.item}</h2><p class="verified">Ордер закрыт</p>
      {:else if order}
        <h2 tabindex="-1" bind:this={orderHeading} title={name(order)}>{name(order)}</h2>
        <div class="meta">{side(order)} · {order.platinum??'—'} пл. за {lot} шт. {variant(order)?' · '+variant(order):''}{order.visible===false?' · Скрыт':''}</div>
        <dl>
          <div><dt>В ордере</dt><dd>{order.quantity}</dd></div>
          <div title={data.stock?.reason}><dt>Доступно</dt><dd>{data.stock?.available??'—'}</dd></div>
          <div><dt>Резерв</dt><dd>{data.stock?.reserved??'—'}</dd></div>
        </dl>
        {#if data.reason}<p class="result">{data.reason}</p>
        {:else if data.stock?.available==null && data.stock?.reason && !current?.closed}
          <small>{current?.exchange?'Остаток обновится после синхронизации.':data.stock.reason}</small>
        {/if}
        {#if data.candidates.length>1 && !current?.closed}<button class="switch" onclick={()=>load(current.id)}>Другой вариант</button>{/if}
      {:else}
        {#if !browse}<p class="result">{data.reason||'Выбери ордер'}</p>{/if}
        <div class="options" class:variants={!browse}>
          {#each choices as o}
            <button title={'№ '+o.id} onclick={()=>load(data.id,o.id,browse)}><strong>{name(o)}</strong> · {o.quantity} шт. <small>№ {o.id.slice(-6)}</small><br/>
              {side(o)} · {o.platinum??'—'} пл. / {o.perTrade||1} шт. {variant(o)} {o.visible===false?' · Скрыт':''}
            </button>
          {:else}<p>{browse?'Нет ордеров. Обнови список WFM.':'Нет подходящих ордеров'}</p>{/each}
        </div>
      {/if}
      {#if current}
       <div class="actions">
        <h3>Скопировать ответ <button onclick={()=>lang=lang==='RU'?'EN':'RU'}>{lang}</button></h3>
        <div class="replies">
          {#each replies[lang] as text}<button title={text} onclick={()=>reply(text)}>{text}</button>{/each}
        </div>
        <div class="states">
          {#each Object.entries(labels) as [key,label]}
            <button class={key} aria-pressed={current.status===key} disabled={current.closed} onclick={()=>run(async()=>{await api.status(current.id,key);await load(current.id,data.selected);})}>{label}</button>
          {/each}
        </div>
       </div>
      {/if}
    </section>
    <section class="sheet actions deal">
      {#if current?.closed}
        <h2>Ордер учтён</h2>
        <p class="verified">{current.exchange?'Обмен записан в EE.log':'WFM подтвердил закрытие ордера'}</p>
        <p>{current.exchanged} шт. · {current.actual_total} пл.</p>
        <div class="line balance"><span>Остаток</span><strong>{current.before} → {current.remaining}</strong></div>
        <p>{current.exchange?'Обмен уже записан в EE.log.':'В статистику попадёт только подтверждённый обмен из EE.log.'}</p>
        <p>Для обновления инвентаря запусти синхронизацию.</p>
        <button onclick={()=>load(null,'',true)}>Мои ордера</button>
      {:else if current?.ambiguous_exchange && !current?.exchange}
        <h2>Уточни обмен</h2>
        <p class="result">Несколько обращений одного игрока. Сверь запись EE.log и выбери нужный ордер для корректировки без сделки.</p>
        <button onclick={()=>load(null,'',true)}>Мои ордера</button>
      {:else if current?.uncertain}
        <h2>Проверь WFM</h2>
        <p class="result">Результат не подтверждён. Сверь остаток и историю на WFM. Запрос не повторялся.</p>
      {:else if review}
        <h2>Проверка</h2>
        <p class="summary">{review.summary}</p>
        {#if review.action==='close'}<div class="line balance"><span>Остаток</span><strong>{order.quantity} → {order.quantity-qty}</strong></div>{/if}
        <button class="primary" onclick={confirm}>Подтвердить</button>
        <button onclick={()=>review=null}>Назад</button>
      {:else if order}
        {#if editing}
          <h2>Корректировка</h2>
          <label>Новый остаток<input type="number" min="1" step={lot} bind:value={qty}/></label>
          <label>За {lot} шт., пл.<input type="number" min="1" max="900000" bind:value={editPrice}/></label>
          <p>{order.quantity} → {qty??'—'} шт. · {order.platinum} → {editPrice??'—'} пл. за лот. Без сделки.</p>
          <button class="primary" disabled={!Number.isInteger(qty)||qty<1||qty%lot!==0||!Number.isInteger(editPrice)||editPrice<1||editPrice>900000||(qty===order.quantity&&editPrice===order.platinum)} onclick={()=>preview('update')}>Проверить</button>
        {:else}
        <h2>Сделка</h2>
        {#if current?.exchange}<p class="verified">EE.log · {qty} шт. за {total} пл.</p>
          {#if current.quantity && current.quantity!==qty}<small class="result">В обращении {current.quantity} шт.</small>{/if}{/if}
        {#if !current?.exchange_order_id}
        <label>Количество<input type="number" min="1" step={lot} bind:value={qty} disabled={!!current?.exchange} oninput={e=>total=Number(e.currentTarget.value)/lot*order.platinum}/></label>
        <label>Итого за обмен, пл.<input type="number" min="1" bind:value={total} disabled={!!current?.exchange}/></label>
        {/if}
        <div class="line balance"><span>Остаток</span><strong>{order.quantity} → {qty>0&&qty<=order.quantity?order.quantity-qty:'—'}</strong></div>
        {#if total!==expected}<small class="result">На WFM · {expected||'—'} пл.</small>{/if}
        <button class="primary" disabled={!Number.isInteger(total)||total<1||!Number.isInteger(qty)||qty<1||qty>order.quantity||qty%lot!==0} onclick={()=>preview('close')}>
          {current?.exchange_order_id?(qty===order.quantity?'Закрыть на WFM':'Уменьшить на WFM'):order.type==='sell'?'Продано':'Куплено'}</button>
        <h3>Без сделки</h3>
        {/if}
        <button onclick={()=>{editing=!editing;editPrice=order.platinum;qty=editing?order.quantity:current?.exchanged||current?.quantity||lot;total=current?.actual_total??expected;}}>{editing?'К сделке':'Цена и количество'}</button>
        <button class="remove" onclick={()=>preview('delete')}>Снять ордер</button>
      {:else}<p class="blank">Выбери ордер для сделки</p>{/if}
    </section>
   </div>
  {/if}
  <footer><span role="status" aria-live="polite" aria-atomic="true" title={note}>{#if toastVisible&&!creating&&!needsCheck&&!busy&&!note}<span class="desk-toast"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="m3 8 3 3 7-7"/></svg>Готово</span>{:else}{creating?(draftWhispers?'Новые обращения: '+draftWhispers+' · сохранены в очереди':'Торговый стол · Ctrl+Shift+T'):needsCheck?(note||'Публикация не подтверждена. Сверь свои ордера перед новой попыткой.'):busy?'Проверяю…':note||'Команды копируются в буфер. Отправка вручную.'}{/if}</span>
    {#if !settings && !creating}<button disabled={busy} onclick={()=>run(refreshed)}>{needsCheck?'Сверить ордера':'Обновить WFM'}</button>{/if}
  </footer>
 </main>
</div>
