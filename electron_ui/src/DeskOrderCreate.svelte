<script>
  import {onMount,tick,untrack} from 'svelte';
  import {variantFields,variantText,quoteIsFresh,orderIssue} from './market-terminal.mjs';
  import {previewArgs,priceCue,titleOf,plainError} from './desk-order-draft.mjs';
  let {api,connected,now,onexit,onorders,onlock,onpending}=$props();
  const limit=8;
  let query=$state(''),rows=$state.raw([]),offset=$state(0),total=$state(0),searching=$state(false),searchError=$state(''),catalogStale=$state(false);
  let picked=$state.raw(null),book=$state.raw(null),variant=$state.raw({}),side=$state('buy'),loading=$state(false),bookError=$state(''),invalid=$state(false);
  let price=$state(),quantity=$state(1),lot=$state(1),advanced=$state(false),working=$state(''),review=$state.raw(null),outcome=$state.raw(null),feedback=$state('');
  let searchBox=$state(null),heading=$state(null),reviewHeading=$state(null),reviewButton=$state(null),pageTitle=$state(null);
  let mounted=false,debounce,searchSeq=0,bookSeq=0,epoch=0;
  let item=$derived(book?.item||picked),fields=$derived(variantFields(item)),fresh=$derived(quoteIsFresh(book,now) && book?.item?.stale===false && !invalid);
  let stock=$derived(fresh && Number.isSafeInteger(book?.available) ? book.available : null);
  let cue=$derived(fresh ? priceCue(book,variant,side,lot,now) : null);
  let amount=$derived(Number.isSafeInteger(price) && price>0 && price<=900000 && Number.isSafeInteger(quantity) && quantity>0 && quantity<=9999 && quantity%lot===0 ? price*(quantity/lot):null);
  let reason=$derived.by(()=>{
    if(connected!==true)return 'Войди в WFM в основном приложении.';
    if(!picked)return 'Найди предмет в каталоге.';
    if(loading)return side==='sell'?'Проверяем предложения и свободный остаток…':'Проверяем предложения…';
    if(catalogStale)return 'Каталог устарел. Обнови поиск.';
    if(bookError)return bookError;
    if(invalid)return 'Данные изменились. Обнови предложения.';
    if(!fresh)return 'Обнови предложения, чтобы проверить ордер.';
    return orderIssue({item,fields,variant,side,price,quantity,perTrade:lot,available:stock,stockReason:book?.stock_reason});
  });
  const clean=()=>{epoch++;review=null;feedback='';};
  function reset(){
    clean();bookSeq++;picked=null;book=null;variant={};price=undefined;quantity=1;lot=1;advanced=false;
    loading=false;invalid=false;bookError='';
  }
  function searchPage(next=0,delay=false,force=false){
    if(working==='confirm'||outcome)return;
    const seq=++searchSeq,q=query.trim();clearTimeout(debounce);reset();rows=[];total=0;offset=next;searchError='';catalogStale=false;
    searching=!!q;if(!q)return;
    const run=async()=>{
      try{
        const result=await api.search({query:q,category:'all',offset:next,limit,...(force?{force:true}:{})});
        if(!mounted||seq!==searchSeq)return;
        rows=result.items;total=result.total;catalogStale=result.stale===true;
      }catch(e){if(mounted&&seq===searchSeq)searchError=plainError(e);}
      finally{if(mounted&&seq===searchSeq)searching=false;}
    };
    if(delay)debounce=setTimeout(run,220);else void run();
  }
  async function loadBook(force=false){
    if(!picked||outcome)return;
    clean();const seq=++bookSeq,id=picked.item_id;
    loading=true;bookError='';invalid=false;book=null;
    try{
      const data=await api.book({item_id:id,...variant,include_stock:side==='sell',force});
      if(!mounted||seq!==bookSeq)return;
      if(data?.item?.item_id!==id)throw Error('Предмет в ответе WFM не совпадает. Обнови предложения.');
      book=data;picked=data.item;if(!data.item.bulk)lot=1;
    }catch(e){if(mounted&&seq===bookSeq)bookError=plainError(e);}
    finally{if(mounted&&seq===bookSeq)loading=false;}
  }
  async function pick(row){
    if(!row||working||outcome)return;
    if(row.item_id!==picked?.item_id){reset();picked=row;void loadBook();}
    await tick();heading?.focus();
  }
  function changeSide(next){
    if(next===side)return;
    side=next;price=undefined;void loadBook();
  }
  function changeVariant(key,value){
    const next={...variant};if(value==='')delete next[key];else next[key]=key==='subtype'?value:Number(value);
    variant=next;price=undefined;void loadBook();
  }
  async function prepare(){
    if(working||review||outcome||reason||!quoteIsFresh(book))return;
    const version=epoch,request=previewArgs(item,variant,side,price,quantity,lot);
    working='preview';feedback='';
    try{
      const result=await api.preview(request);
      if(!mounted||version!==epoch)return;
      if(!result?.ticket||!result.summary||!Number.isFinite(result.expires_in)||result.expires_in<=0)throw Error('Не удалось подготовить подтверждение. Проверь параметры ещё раз.');
      review={...result,request,deadline:Date.now()+result.expires_in*1000};
      await tick();reviewHeading?.focus();
    }catch(e){if(mounted&&version===epoch)feedback=plainError(e);}
    finally{if(mounted)working='';}
  }
  async function editReview(message=''){
    clean();feedback=message;await tick();reviewButton?.focus();
  }
  function expired(){return review && (Date.now()>=review.deadline || !quoteIsFresh(book) || invalid);}
  $effect(()=>{
    const r=review,clock=now;
    if(r && (clock>=r.deadline || !quoteIsFresh(book,clock)))untrack(()=>void editReview('Время проверки истекло. Проверь ордер заново.'));
  });
  async function submit(){
    if(!review||working||outcome)return;
    if(expired()||reason){await editReview('Данные изменились. Проверь ордер заново.');return;}
    try{onpending(true);}catch{await editReview('Не удалось сохранить защиту от повторной отправки. Проверь настройки хранилища.');return;}
    const {ticket,request}=review;working='confirm';onlock(true);review=null;
    try{
      const result=await api.confirm(ticket);
      if(!mounted)return;
      const verified=result?.mutation_confirmed===true && result.uncertain===false;
      if(verified)onpending(false);
      outcome={verified,request,id:verified && typeof result.order_id==='string'?result.order_id:'',text:verified?'':(result?.message||'WFM не подтвердил публикацию.')};
    }catch(e){
      if(mounted)outcome={verified:false,request,text:plainError(e)};
    }finally{
      if(mounted){working='';onlock(false);await tick();pageTitle?.focus();}
    }
  }
  export function changed(event){
    if(outcome||working==='confirm'||!picked||event==='wfm_whisper')return;
    if(event==='inventory_changed' && side!=='sell')return;
    bookSeq++;loading=false;invalid=true;clean();feedback='Обнови предложения: данные изменились.';
  }
  export function back(){
    if(working==='confirm'||working==='reconcile')return;
    if(review)void editReview();else onexit();
  }
  async function showOrders(){
    if(!outcome||working)return;working='reconcile';onlock(true);feedback='';
    try{await onorders(outcome);}
    catch(e){if(mounted)feedback=plainError(e);}
    finally{if(mounted){working='';onlock(false);}}
  }
  onMount(()=>{mounted=true;searchBox?.focus();return()=>{mounted=false;searchSeq++;bookSeq++;epoch++;clearTimeout(debounce);};});
</script>

<section class="order-create" aria-label="Создание ордера">
 {#if review || outcome || working==='confirm'}
  <div class="order-ceremony">
   <div class="order-seal" aria-hidden="true"><svg viewBox="0 0 32 32"><path d="M16 2 29 16 16 30 3 16Z M8 16h16 M16 8v16"/></svg></div>
   {#if working==='confirm'}
    <div><small>WARFRAME MARKET</small><h2>Публикуем ордер…</h2><p role="status">Ждём ответа WFM. Повторно отправлять ничего не нужно.</p></div>
   {:else if review}
    <div class="order-receipt"><small>ПРОВЕРКА ПЕРЕД ПУБЛИКАЦИЕЙ</small><h2 tabindex="-1" bind:this={reviewHeading}>Всё верно?</h2>
      <p class="receipt-summary">{review.summary}</p><p class="order-caption">После подтверждения ордер станет виден другим игрокам на WFM.</p></div>
   {:else}
    <div class="order-receipt" class:order-warning={!outcome.verified}><small>WARFRAME MARKET</small>
     <h2 tabindex="-1" bind:this={pageTitle}>{outcome.verified?'Ордер опубликован':'Публикация не подтверждена'}</h2>
     <p class="receipt-name">{titleOf(item)}</p><p>{outcome.request.type==='sell'?'Продажа':'Покупка'} · {quantity} шт. · {amount} пл. всего</p>
     {#if !outcome.verified}<p>{outcome.text}</p><p>Проверь свои ордера перед новой попыткой. Запрос не повторялся.</p>{/if}
    </div>
   {/if}
  </div>
  <div class="order-command">
   {#if review}<button class="order-secondary" onclick={()=>editReview()}>Исправить</button>
    <button class="order-primary" onclick={submit}>Опубликовать на WFM</button>
   {:else if outcome}<span class="order-hint" role="status">{feedback}</span><button class="order-primary" disabled={!!working} onclick={showOrders}>
    {working?'Проверяем…':outcome.verified?'К моим ордерам':'Сверить мои ордера'}</button>{/if}
  </div>
 {:else}
  <div class="order-workspace">
   <section class="order-catalog">
    <h2>Найти предмет</h2>
    <label class="order-search"><span aria-hidden="true">⌕</span>
      <input type="search" bind:this={searchBox} placeholder="Название на русском или английском" aria-label="Поиск предмета RU / EN" maxlength="160" value={query} oninput={e=>{query=e.currentTarget.value;searchPage(0,true);}}
       onkeydown={e=>{if((e.key==='ArrowDown'||e.key==='Enter') && rows.length){e.preventDefault();e.currentTarget.closest('section')?.querySelector('.order-hit')?.focus();}}}/></label>
    {#if searchError||catalogStale}<p class="order-warning">{searchError||'Показан сохранённый каталог.'} <button class="order-link" onclick={()=>searchPage(offset,false,true)}>Обновить поиск</button></p>{/if}
    <div class="order-results" aria-label="Результаты поиска" aria-busy={searching}>
     {#each rows as row (row.item_id)}
      <button class="order-hit" aria-pressed={picked?.item_id===row.item_id} onclick={()=>pick(row)}>
        <span><strong>{titleOf(row)}</strong>{#if row.name_en && row.name_en!==titleOf(row)}<small>{row.name_en}</small>{/if}</span><i aria-hidden="true">›</i></button>
     {:else}<p class="order-quiet" role="status">{searching?'Ищем в каталоге…':searchError?'':query.trim()?'Совпадений нет. Попробуй другое название.':'Ищи по любому фрагменту названия, например «поток».'}</p>{/each}
    </div>
    {#if total>limit}<div class="order-pager"><button aria-label="Назад по каталогу" disabled={!offset} onclick={()=>searchPage(Math.max(0,offset-limit))}>‹</button>
      <small>{offset+1}–{offset+rows.length} из {total}</small><button aria-label="Дальше по каталогу" disabled={offset+rows.length>=total} onclick={()=>searchPage(offset+limit)}>›</button></div>{/if}
   </section>
   <section class="order-editor" aria-label="Параметры ордера">
    {#if item}
      <div class="order-itemhead"><small>ПРЕДМЕТ ОРДЕРА</small><h2 tabindex="-1" bind:this={heading}>{titleOf(item)}</h2></div>
      <div class="order-types" role="group" aria-label="Тип ордера">
        <button aria-pressed={side==='buy'} onclick={()=>changeSide('buy')}>Купить</button><button aria-pressed={side==='sell'} onclick={()=>changeSide('sell')}>Продать</button></div>
      {#if fields.length}<div class="order-variants">
       {#each fields as f (f.key)}<label>{f.label}<select value={variant[f.key]??''} onchange={e=>changeVariant(f.key,e.currentTarget.value)}>
        <option value="">Выбери</option>{#each f.options as choice}<option value={choice}>{f.key==='subtype'?variantText({subtype:choice},item?.subtype_labels):choice}</option>{/each}
       </select></label>{/each}</div>{/if}
      <div class="order-marketline"><span class:order-fresh={fresh}>{loading?'Проверяем WFM…':fresh?'Рынок онлайн':'Нет свежих данных'}</span>
        <button class="order-link" disabled={loading} onclick={()=>loadBook(true)}>Обновить</button></div>
      {#if side==='sell'}<p class="order-stock">{stock===null?'Свободный остаток не подтверждён':'Свободно для продажи: '+stock+' шт.'}</p>{/if}
      <div class="order-terms">
       <label>Количество, шт.<input type="number" min="1" max="9999" step={lot} value={quantity??''} oninput={e=>{quantity=e.currentTarget.valueAsNumber;clean();}}/></label>
       <label>Цена за {lot} шт., пл.<input type="number" min="1" max="900000" placeholder="Своя цена" value={price??''} oninput={e=>{price=e.currentTarget.valueAsNumber;clean();}}/></label>
      </div>
      {#if cue!=null}<button class="order-cue" onclick={()=>{if(!quoteIsFresh(book))return;price=cue;clean();}} title="Подставить цену сопоставимого ордера онлайн">{side==='sell'?'Продавцы от':'Покупатели до'} {cue} пл. за {lot} шт. <b>Подставить</b></button>
      {:else if fresh && fields.every(f=>f.options.includes(variant[f.key]))}<small>Сопоставимых цен онлайн нет. Введи свою.</small>{/if}
      {#if item.bulk}<button class="order-link order-lot-toggle" aria-expanded={advanced} onclick={()=>advanced=!advanced}>Размер лота: {lot} шт. ▾</button>
       {#if advanced}<label class="order-lot">Штук в одном лоте<select value={lot} onchange={e=>{lot=Number(e.currentTarget.value);price=undefined;clean();}}>
        {#each [1,2,3,4,5,6] as n}<option value={n}>{n}</option>{/each}</select></label>{/if}{/if}
    {:else}
      <div class="order-intro"><div class="order-emblem" aria-hidden="true"></div><small>WARFRAME MARKET</small><h2>Что выставляем?</h2>
        <p>Выбери предмет слева, затем укажи покупку или продажу и свою цену.</p></div>
    {/if}
   </section>
  </div>
  <div class="order-command">
    <div class="order-hint" role="status">{#if item}<strong>Итого: {amount??'—'} пл.</strong>{/if}
     <span class:order-warning={!!feedback}>{working==='preview'?'Проверяем ордер…':feedback||reason||'Готово к проверке. Пока ничего не опубликовано.'}</span></div>
    <button class="order-primary" bind:this={reviewButton} disabled={!!working||!!reason} onclick={prepare}>Проверить ордер</button>
  </div>
 {/if}
</section>
