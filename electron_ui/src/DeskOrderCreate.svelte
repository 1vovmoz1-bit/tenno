<script>
  import {onMount,tick} from 'svelte';
  import {variantFields,variantText,quoteIsFresh,orderIssue} from './market-terminal.mjs';
  import {previewArgs,priceCue,titleOf,plainError} from './desk-order-draft.mjs';
  let {api,connected,now,onexit,onorders,onlock,onpending}=$props();
  const limit=8;
  let query=$state(''),rows=$state.raw([]),offset=$state(0),total=$state(0),searching=$state(false),searchError=$state(''),catalogStale=$state(false);
  let picked=$state.raw(null),book=$state.raw(null),variant=$state.raw({}),side=$state('buy'),loading=$state(false),bookError=$state(''),invalid=$state(false);
  let price=$state(),quantity=$state(1),lot=$state(1),advanced=$state(false),working=$state(''),outcome=$state.raw(null),feedback=$state('');
  let searchBox=$state(null),heading=$state(null),publishButton=$state(null),pageTitle=$state(null);
  let mounted=false,scopeActive=true,debounce,searchSeq=0,bookSeq=0,epoch=0;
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
    if(!fresh)return 'Обнови предложения перед публикацией.';
    return orderIssue({item,fields,variant,side,price,quantity,perTrade:lot,available:stock,stockReason:book?.stock_reason});
  });
  const clean=()=>{epoch++;feedback='';};
  function reset(){
    clean();bookSeq++;picked=null;book=null;variant={};price=undefined;quantity=1;lot=1;advanced=false;
    loading=false;invalid=false;bookError='';
  }
  function searchPage(next=0,delay=false,force=false){
    if(working||outcome)return;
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
    if(working||!picked||outcome)return;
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
    if(working||next===side)return;
    side=next;price=undefined;void loadBook();
  }
  function changeVariant(key,value){
    if(working)return;
    const next={...variant};if(value==='')delete next[key];else next[key]=key==='subtype'?value:Number(value);
    variant=next;price=undefined;void loadBook();
  }
  function cancelPreview(message='Публикация отменена. Ордер не отправлен.'){
    if(working!=='preview')return;
    clean();feedback=message;
  }
  async function publish(){
    if(!mounted||!scopeActive||working||outcome||reason||!quoteIsFresh(book))return;
    // The single labelled publication click is final user intent. Keep the two-step
    // server guard internal; only this immutable, still-current draft may be submitted.
    const version=epoch,request=Object.freeze(previewArgs(item,variant,side,price,quantity,lot));
    const started=performance.now();
    working='preview';feedback='';
    try{
      const result=await api.preview(request);
      if(!mounted||!scopeActive||version!==epoch)return;
      if(connected!==true||invalid||reason||!quoteIsFresh(book)){
        feedback='Данные изменились. Обнови предложения и попробуй снова.';return;
      }
      if(typeof result?.ticket!=='string'||!result.ticket||typeof result.summary!=='string'||!result.summary||
          !Number.isFinite(result.expires_in)||result.expires_in<=0){
        feedback='WFM не вернул действительное подтверждение. Проверь данные и попробуй снова.';return;
      }
      // Use the start of the round trip, not its end, as a conservative bound on expiry.
      if(performance.now()-started>=result.expires_in*1000){
        feedback='Время проверки истекло. Попробуй опубликовать ещё раз.';return;
      }
      try{onpending(true);}catch{feedback='Не удалось сохранить защиту от повторной отправки. Проверь настройки хранилища.';return;}
      working='confirm';onlock(true);
      try{
        const reply=await api.confirm(result.ticket);
        if(!mounted)return;
        const verified=reply?.mutation_confirmed===true && reply.uncertain===false;
        const resultInfo={verified,request,id:verified && typeof reply.order_id==='string'?reply.order_id:'',text:verified?'':(reply?.message||'WFM не подтвердил публикацию.')};
        if(!verified){outcome=resultInfo;return;}
        // No success receipt: go straight to the matching private order. A failed
        // read must never fall back to the publication button or resend the POST.
        try{await onorders(resultInfo);}
        catch(e){if(mounted)outcome={...resultInfo,text:plainError(e)};}
      }catch(e){
        if(mounted)outcome={verified:false,request,text:plainError(e)};
      }
    }catch(e){if(mounted&&version===epoch)feedback=plainError(e);}
    finally{
      if(mounted){working='';onlock(false);await tick();if(outcome)pageTitle?.focus();else publishButton?.focus();}
    }
  }
  export function changed(event){
    if(outcome||working==='confirm'||!picked||event==='wfm_whisper')return;
    if(event==='inventory_changed' && side!=='sell')return;
    bookSeq++;loading=false;invalid=true;clean();feedback='Обнови предложения: данные изменились.';
  }
  export function back(){
    if(working==='confirm'||working==='reconcile')return;
    if(working==='preview')cancelPreview();else onexit();
  }
  async function showOrders(){
    if(!outcome||working)return;working='reconcile';onlock(true);feedback='';
    try{await onorders(outcome,true);}
    catch(e){if(mounted)feedback=plainError(e);}
    finally{if(mounted){working='';onlock(false);}}
  }
  onMount(()=>{
    mounted=true;searchBox?.focus();
    const blur=()=>{scopeActive=false;cancelPreview('Торговый стол потерял фокус. Ордер не отправлен.');};
    const focus=()=>{scopeActive=true;};
    const pagehide=()=>{scopeActive=false;cancelPreview();};
    window.addEventListener('blur',blur);window.addEventListener('focus',focus);window.addEventListener('pagehide',pagehide);
    document.addEventListener('visibilitychange',visibility);
    function visibility(){if(document.visibilityState==='hidden')pagehide();}
    return()=>{mounted=false;scopeActive=false;searchSeq++;bookSeq++;epoch++;clearTimeout(debounce);
      window.removeEventListener('blur',blur);window.removeEventListener('focus',focus);window.removeEventListener('pagehide',pagehide);
      document.removeEventListener('visibilitychange',visibility);};
  });
</script>

<section class="order-create" aria-label="Создание ордера">
 {#if outcome}
  <div class="order-ceremony">
   <div class="order-seal" aria-hidden="true"><svg viewBox="0 0 32 32"><path d="M16 2 29 16 16 30 3 16Z M8 16h16 M16 8v16"/></svg></div>
    <div class="order-receipt order-warning"><small>WARFRAME MARKET</small>
     <h2 tabindex="-1" bind:this={pageTitle}>{outcome.verified?'Не удалось открыть ордер':'Публикация не подтверждена'}</h2>
     <p class="receipt-name">{titleOf(item)}</p><p>{outcome.request.type==='sell'?'Продажа':'Покупка'} · {quantity} шт. · {amount} пл. всего</p>
     <p>{outcome.text}</p><p>{outcome.verified?'WFM подтвердил создание. Обнови список, не отправляя ордер повторно.':'Проверь свои ордера перед новой попыткой. Запрос не повторялся.'}</p>
    </div>
  </div>
  <div class="order-command">
    <span class="order-hint" role="status">{feedback}</span><button class="order-primary" disabled={!!working} onclick={showOrders}>
    {working?'Проверяем…':'Сверить мои ордера'}</button>
  </div>
 {:else}
  <div class="order-workspace" inert={!!working} aria-busy={!!working}>
   <section class="order-catalog">
    <h2>Найти предмет</h2>
    <label class="order-search"><span aria-hidden="true">⌕</span>
      <input type="search" bind:this={searchBox} placeholder="Название на русском или английском" aria-label="Поиск предмета RU / EN" maxlength="160" value={query} disabled={!!working} oninput={e=>{if(working)return;query=e.currentTarget.value;searchPage(0,true);}}
       onkeydown={e=>{if((e.key==='ArrowDown'||e.key==='Enter') && rows.length){e.preventDefault();e.currentTarget.closest('section')?.querySelector('.order-hit')?.focus();}}}/></label>
    {#if searchError||catalogStale}<p class="order-warning">{searchError||'Показан сохранённый каталог.'} <button class="order-link" disabled={!!working} onclick={()=>searchPage(offset,false,true)}>Обновить поиск</button></p>{/if}
    <div class="order-results" aria-label="Результаты поиска" aria-busy={searching}>
     {#each rows as row (row.item_id)}
      <button class="order-hit" disabled={!!working} aria-pressed={picked?.item_id===row.item_id} onclick={()=>pick(row)}>
        <span><strong>{titleOf(row)}</strong>{#if row.name_en && row.name_en!==titleOf(row)}<small>{row.name_en}</small>{/if}</span><i aria-hidden="true">›</i></button>
     {:else}<p class="order-quiet" role="status">{searching?'Ищем в каталоге…':searchError?'':query.trim()?'Совпадений нет. Попробуй другое название.':'Ищи по любому фрагменту названия, например «поток».'}</p>{/each}
    </div>
    {#if total>limit}<div class="order-pager"><button aria-label="Назад по каталогу" disabled={!!working||!offset} onclick={()=>searchPage(Math.max(0,offset-limit))}>‹</button>
      <small>{offset+1}–{offset+rows.length} из {total}</small><button aria-label="Дальше по каталогу" disabled={!!working||offset+rows.length>=total} onclick={()=>searchPage(offset+limit)}>›</button></div>{/if}
   </section>
   <section class="order-editor" aria-label="Параметры ордера">
    {#if item}
      <div class="order-itemhead"><small>ПРЕДМЕТ ОРДЕРА</small><h2 tabindex="-1" bind:this={heading}>{titleOf(item)}</h2></div>
      <div class="order-types" role="group" aria-label="Тип ордера">
        <button disabled={!!working} aria-pressed={side==='buy'} onclick={()=>changeSide('buy')}>Купить</button><button disabled={!!working} aria-pressed={side==='sell'} onclick={()=>changeSide('sell')}>Продать</button></div>
      {#if fields.length}<div class="order-variants">
       {#each fields as f (f.key)}<label>{f.label}<select disabled={!!working} value={variant[f.key]??''} onchange={e=>changeVariant(f.key,e.currentTarget.value)}>
        <option value="">Выбери</option>{#each f.options as choice}<option value={choice}>{f.key==='subtype'?variantText({subtype:choice},item?.subtype_labels):choice}</option>{/each}
       </select></label>{/each}</div>{/if}
      <div class="order-marketline"><span class:order-fresh={fresh}>{loading?'Проверяем WFM…':fresh?'Рынок онлайн':'Нет свежих данных'}</span>
        <button class="order-link" disabled={!!working||loading} onclick={()=>loadBook(true)}>Обновить</button></div>
      {#if side==='sell'}<p class="order-stock">{stock===null?'Свободный остаток не подтверждён':'Свободно для продажи: '+stock+' шт.'}</p>{/if}
      <div class="order-terms">
       <label>Количество, шт.<input type="number" min="1" max="9999" step={lot} disabled={!!working} value={quantity??''} oninput={e=>{if(working)return;quantity=e.currentTarget.valueAsNumber;clean();}}/></label>
       <label>Цена за {lot} шт., пл.<input type="number" min="1" max="900000" placeholder="Своя цена" disabled={!!working} value={price??''} oninput={e=>{if(working)return;price=e.currentTarget.valueAsNumber;clean();}}/></label>
      </div>
      {#if cue!=null}<button class="order-cue" disabled={!!working} onclick={()=>{if(working||!quoteIsFresh(book))return;price=cue;clean();}} title="Подставить цену сопоставимого ордера онлайн">{side==='sell'?'Продавцы от':'Покупатели до'} {cue} пл. за {lot} шт. <b>Подставить</b></button>
      {:else if fresh && fields.every(f=>f.options.includes(variant[f.key]))}<small>Сопоставимых цен онлайн нет. Введи свою.</small>{/if}
      {#if item.bulk}<button class="order-link order-lot-toggle" aria-expanded={advanced} disabled={!!working} onclick={()=>{if(!working)advanced=!advanced;}}>Размер лота: {lot} шт. ▾</button>
       {#if advanced}<label class="order-lot">Штук в одном лоте<select disabled={!!working} value={lot} onchange={e=>{if(working)return;lot=Number(e.currentTarget.value);price=undefined;clean();}}>
        {#each [1,2,3,4,5,6] as n}<option value={n}>{n}</option>{/each}</select></label>{/if}{/if}
    {:else}
      <div class="order-intro"><div class="order-emblem" aria-hidden="true"></div><small>WARFRAME MARKET</small><h2>Что выставляем?</h2>
        <p>Выбери предмет слева, затем укажи покупку или продажу и свою цену.</p></div>
    {/if}
   </section>
  </div>
  <div class="order-command">
    <div class="order-hint" role="status">{#if item}<strong>Итого: {amount??'—'} пл.</strong>{/if}
     <span class:order-warning={!!feedback}>{feedback|| (working==='preview'?'Проверяем параметры WFM…':working==='confirm'?'Публикуем ордер. Ждём WFM…':reason||'Ордер будет виден другим игрокам на WFM.')}</span></div>
    <button class="order-primary" bind:this={publishButton} disabled={!!working||!!reason} onclick={publish}>Опубликовать на WFM</button>
  </div>
 {/if}
</section>
