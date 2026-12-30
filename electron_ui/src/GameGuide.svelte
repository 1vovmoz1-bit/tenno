<script>
  import RelicSources from './RelicSources.svelte';
  import {onMount, tick} from 'svelte';
  import {sanitizeModCardText} from './mod-card-theme.mjs';
  import GuideRewards from './GuideRewards.svelte';
  import {relicArt} from './relic-art.mjs';
  import {guideCategories as categories, catalogImage, searchCatalog} from './catalog-search.mjs';

  let query=$state(''), category=$state('all'), items=$state.raw([]), position=$state(0);
  let missing=$state([]), revision='';
  let status=$state('Читаю локальный справочник…'), loading=$state(false), retry=$state(false);
  let expanded=$state(false), search, details, list, disposed=false;
  const labels=new Map(categories);
  let results=$derived(searchCatalog(items,query,category));
  let start=$derived(Math.floor(position/8)*8);
  let shown=$derived(results.slice(start,start+8));
  let item=$derived(results[position] || shown[0]);
  let missingSection=$derived(category!=='all' && missing.includes(category) && !items.some(row=>row.category===category));
  let title=$derived(item?.name_ru || item?.search_alias || item?.name);
  let fish=$derived(item?.category==='Fish');
  let fields=$derived(item ? [
    ['Локация',item.zone], [fish?'Водоём':'Месторождение',item.habitat],
    [fish?'Фаза / погода':'Время',item.phase], ['Приманка',item.bait],
    [fish?'Копьё':'Инструмент',item.equipment], ['Редкость',item.rarity],
    ['Переработка',item.refinement]
  ].filter(([,value])=>value) : []);
  function reset(){position=0;expanded=false;if(list)list.scrollTop=0;}
  function page(direction){
    const next=start+direction*8;
    if(next<0 || next>=results.length)return;
    position=next;expanded=false;list.scrollTop=0;search.focus();
  }
  let lastWheel=-Infinity;
  function wheel(event){
    if(event.ctrlKey || !event.deltaY)return;
    const down=event.deltaY>0;
    if(down ? list.scrollTop+list.clientHeight<list.scrollHeight-1 : list.scrollTop>1)return;
    if(event.timeStamp-lastWheel<200)return;
    lastWheel=event.timeStamp;
    page(down?1:-1);
  }
  function applyCatalog(data){
    missing=data.failed;
    if(data.unchanged && data.revision===revision)return;
    const previous=item;
    items=data.items;
    revision=data.revision;
    const matches=searchCatalog(items,query,category);
    const index=previous?matches.findIndex(row=>row.category===previous.category && row.name===previous.name):-1;
    position=Math.max(0,index);
    if(index<0)expanded=false;
  }
  async function load(){
    if(loading)return;
    loading=true;retry=false;
    try{
      const cached=await window.gameGuide.catalog(true,revision);
      if(disposed)return;
      if(cached?.ok)applyCatalog(cached.data);
      status=items.length?'Локальные данные · проверяю каталог…':'Локальный каталог пуст · загружаю WFCD…';
      const reply=await window.gameGuide.catalog(false,revision);
      if(disposed)return;
      if(!reply?.ok)throw new Error(reply?.error || 'Справочник недоступен');
      const data=reply.data;
      applyCatalog(data);
      if(data.failed.length || data.stale.length){
        status='Часть каталога WFCD недоступна · показаны локальные данные';
        retry=true;
      }else status='';
    }catch(error){
      if(disposed)return;
      status=items.length?'Не удалось обновить каталог · показаны локальные данные':
        (error?.message || 'Нет соединения с движком');
      retry=true;
    }finally{if(!disposed)loading=false;}
  }
  onMount(()=>{
    search.focus();
    load();
    return ()=>{disposed=true;};
  });
  async function openDetails(index){
    position=index;expanded=true;details.scrollTop=0;
    await tick();details?.focus();
  }
  async function keydown(event){
    if(event.key==='Escape'){event.preventDefault();window.gameGuide.close();return;}
    if(event.altKey || event.ctrlKey || event.metaKey || event.isComposing)return;
    const target=event.target;
    if(target!==search && target!==details && !list?.contains(target))return;
    if(!shown.length)return;
    const move=event.key==='ArrowDown'?1:event.key==='ArrowUp'?-1:0;
    if(move){
      event.preventDefault();position=Math.max(0,Math.min(results.length-1,position+move));
      expanded=false;
      await tick();list?.children[position-start]?.scrollIntoView({block:'nearest'});
      search.focus();
    }else if(event.key==='Enter'){event.preventDefault();openDetails(position);}
  }
</script>

<svelte:window onkeydown={keydown}/>
<div id="guide">
<main>
 <header>
  <div class="identity">
   <i class="regalia" aria-hidden="true"></i>
   <div><small>Tenno Trade <i></i> Справочник</small><div class="archive">Императорский архив</div></div>
  </div>
  <button class="close" title="Закрыть справочник" onclick={()=>window.gameGuide.close()}>Закрыть <kbd>Esc</kbd></button>
 </header>
 <div class="toolbar">
  <div class="search">
   <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.2" cy="10.2" r="6.8"/><path d="m15.4 15.4 5.4 5.4"/></svg>
   <input bind:this={search} bind:value={query} oninput={reset} placeholder="Найти предмет…" aria-label="Найти предмет" aria-controls="matches" aria-activedescendant={shown.length?'match-'+position:undefined} role="combobox" aria-expanded="true" autocomplete="off" spellcheck="false"/>
  </div>
  <div class="picker">
   <i class="glyph" data-icon={category} aria-hidden="true"></i>
   <select aria-label="Категория предметов" bind:value={category} onchange={()=>{reset();search.focus();}}>{#each categories as [value,label] (value)}<option {value}>{label}</option>{/each}</select>
   <svg viewBox="0 0 18 18" aria-hidden="true"><path d="M3 6l6 6 6-6"/></svg>
  </div>
 </div>
 <div class="columns">
  <section class="matches">
   <div class="section-title">
    {#if results.length>8}<button aria-label="Предыдущая страница" disabled={!start} onclick={()=>page(-1)}>‹</button>{:else}Предметы{/if}
    <span>{results.length>8?(start+1)+'–'+(start+shown.length)+' / '+results.length:results.length}</span>
    {#if results.length>8}<button aria-label="Следующая страница" disabled={start+8>=results.length} onclick={()=>page(1)}>›</button>{/if}
   </div>
   <div id="matches" onwheel={wheel} role="listbox" aria-label="Результаты поиска" bind:this={list}>
    {#each shown as row,index (row.ref)}
     <button role="option" aria-selected={row===item} id={'match-'+(start+index)} tabindex="-1" class:current={row===item} onclick={()=>openDetails(start+index)}>
      <i class="mark" aria-hidden="true"></i>
      <span class="listname">{row.name_ru || row.search_alias || row.name}</span>
      {#if category==='all'}<small>{labels.get(row.category)}</small>{/if}
     </button>
    {/each}
   </div>
   {#if !shown.length}
        <p class="empty">{!items.length && loading?'Загрузка справочника…':!items.length?'Локальные данные отсутствуют.':missingSection?'В локальном каталоге нет раздела «'+labels.get(category)+'».':loading?'Пока нет совпадений. Каталог обновляется…':'По запросу ничего не найдено.'}</p>
      {/if}
  </section>
  <div class="dossier" class:absent={!item}>
   <section tabindex="-1" aria-label="Подробности предмета" class="details" bind:this={details}>
    {#if item}
     {#key item.ref}
      <div class="artwell" class:wide={item.category==='Primary'||item.category==='Melee'||item.category==='Secondary'} data-cat={item.category}>
       <div class="itemhead"><small>{labels.get(item.category)}</small><h1>{title}</h1>{#if title!==item.name}<span>{item.name}</span>{/if}</div>
       {#if item.category==='Relics'}
        <div class="specimen"><img src={relicArt(item)} alt=""/></div>
       {:else if catalogImage(item.image)}
        {#key item.image}
         <div class="specimen"><img decoding="async" src={catalogImage(item.image)} alt="" onerror={e=>e.currentTarget.hidden=true}/></div>
        {/key}
       {/if}
      </div>
      <div class="copy">
       {#if item.category==='Relics'}
        {#if expanded}
         <GuideRewards name={item.name}/>
        {:else}
         <button class="show-rewards" onclick={()=>openDetails(position)}>Показать награды <kbd>Enter</kbd></button>
        {/if}
       {:else if fields.length}
        <dl>{#each fields as [label,value] (label)}
         <div><dt><i class="glyph" data-icon={label} aria-hidden="true"></i>{label}</dt><dd>{value}</dd></div>
        {/each}</dl>
       {:else if item.acquisition}
        <div class="how"><h2><i class="glyph" data-icon="Локация" aria-hidden="true"></i>Получение</h2><p><RelicSources text={item.acquisition}/></p></div>
       {/if}
       {#if expanded && item.description}
        <p class="description">{sanitizeModCardText(item.description)}</p>
       {/if}
      </div>
     {/key}
    {/if}
   </section>
   {#if item && (item.wiki || item.guide_source || item.market)}
    <nav aria-label="Сведения о предмете">
     {#if item.wiki}<a href={item.wiki} target="_blank" rel="noreferrer">Wiki</a>{/if}
     {#if item.guide_source}<a href={item.guide_source} target="_blank" rel="noreferrer">Способ добычи</a>{/if}
     {#if item.market}<a href={item.market} target="_blank" rel="noreferrer">WFM</a>{/if}
    </nav>
   {/if}
  </div>
 </div>
 <footer class:warn={retry}>
  <span role="status">{#if status}<i class="lamp"></i>{status}{:else}<span class="keys"><kbd>↑</kbd><kbd>↓</kbd> Выбор</span><span class="keys"><kbd>Enter</kbd> Подробности</span>{/if}</span>
  {#if retry}<button onclick={load}>Повторить</button>{/if}
 </footer>
</main>
</div>
