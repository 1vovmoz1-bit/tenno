<script>
  import RelicSources from './RelicSources.svelte';
  import {onMount} from 'svelte';
  import {sanitizeModCardText as cleanText} from './mod-card-theme.mjs';
  import {categories as types, catalogImage as safeImage} from './catalog-search.mjs';
  let cards=$state.raw([]);
  let total=$state(0);
  let count=$state(0);
  let masteredCount=$state(0);
  let ownedCount=$state(0);
  let failed=$state([]);
  let loading=$state(false);
  let error=$state('');
  let progressKnown=$state(false);
  let synced=$state('');
  let keyword=$state('');
  let type=$state('all');
  let progressFilter=$state('all');
  let page=$state(0);
  const categoryMarks = {
    Warframes: 'M8 7 19 13 24 6 29 13 40 7 36 27 24 43 12 27Z M8 7 23 25 24 43 25 25 40 7 M12 24 19 28 M36 24 29 28',
    Primary: 'M4 20H13L16 16H31V19H44V23H30L26 27H21L18 35H13L15 25 4 29Z M19 16V12H29V16 M23 27 26 33H31L29 25',
    Secondary: 'M8 13H40V22H27L24 28H18L15 37H7L12 21H8Z M12 21H27 M18 28 20 21 M34 13V22',
    Melee: 'M15 28 33 8 42 6 40 15 20 33Z M10 23 25 38 M17 31 7 41 M5 39 9 43 M18 30 35 13',
    'Arch-Gun': 'M5 18H15L20 12H36V18H44V30H35L31 34H18L14 28 5 31Z M18 18H36V30H18Z M24 18V30 M30 18V30',
    'Arch-Melee': 'M24 7V42 M13 12 24 16 35 12 40 6Q46 18 39 29L32 21 24 24 16 21 9 29Q2 18 8 6Z',
    Archwing: 'M24 20 4 8 8 22 17 26 12 26 21 37 24 28 27 37 36 26 31 26 40 22 44 8Z M8 17 18 22 M40 17 30 22',
    SentinelWeapons: 'M24 5 39 14 35 31 24 42 13 31 9 14Z M24 15 31 22 24 29 17 22Z M9 14 4 25 13 31 M39 14 44 25 35 31',
    Fish: 'M5 24Q17 7 34 21L43 14V34L34 27Q17 41 5 24Z M16 16 23 10 29 18 M19 17Q24 24 19 31 M13 23H14',
    Ores: 'M4 32 12 15 26 8 39 15 44 31 31 39 13 38Z M12 15 23 20 39 15 M23 20 18 31 4 32 M18 31 31 39 34 26 23 20 M34 26 44 31',
    Gems: 'M5 18 14 8H34L43 18 24 41Z M5 18H43 M14 8 17 18 24 41 31 18 34 8 M17 18 24 8 31 18',
  };
  const labels=new Map(types);
  const number=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2});
  const title=row=>row.name_ru || row.search_alias || row.name;
  let selectedRef=$state(null);
  let selected=$state.raw(null);
  let grid, timer, revision, opening=false, listRequest=0, detailRequest=0;
  let description=$derived(cleanText(selected?.description_ru ||
    (/[а-яё]/i.test(selected?.description || '') ? selected.description : '')));
  function clearSelection(){
    ++detailRequest;
    selectedRef=null;
    selected=null;
  }
  function resetResults(delay=0){
    clearSelection();
    cards=[];
    total=0;
    if(grid)grid.scrollTop=0;
    // Let the first load finish, then query its generation with the latest filters.
    if(opening)return;
    clearTimeout(timer);
    ++listRequest;
    loading=true;
    timer=setTimeout(()=>load(),delay);
  }
  async function selectItem(ref){
    if(opening)return;
    const request=++detailRequest;
    selectedRef=ref;
    selected=null;
    try{
      const result=await window.tenno.call('item_database',{revision,detail_ref:ref});
      if(request!==detailRequest)return;
      if(!result?.ok || result.data?.detail?.ref!==ref)
        throw new Error(result?.error||'Не удалось прочитать сведения о предмете');
      selected=result.data.detail;
    }catch(e){
      if(request===detailRequest){clearSelection();error=String(e?.message||e).slice(0,230);}
    }
  }
  function release(value){
    if(value)window.tenno.call('item_database',{revision:value,release:true}).catch(()=>{});
  }
  async function load(refresh=false,nextPage=0,reopen=false){
    clearTimeout(timer);
    const request=++listRequest;
    const query={keyword,category:type,progress:progressFilter,page:nextPage};
    opening=!revision || refresh || reopen;
    if(opening)clearSelection();
    else query.revision=revision;
    loading=true;error='';
    try{
      if(!window.tenno?.call)throw new Error('База доступна в Electron.');
      const result=await window.tenno.call('item_database',{...query,refresh});
      const data=result?.data;
      if(request!==listRequest){
        if(!query.revision)release(data?.revision);
        return;
      }
      if(!result?.ok || !data?.revision)throw new Error(result?.error||'Не удалось прочитать справочник');
      revision=data.revision;
      failed=data.failed||[];
      progressKnown=data.progress_known===true;
      synced=data.synced||'';
      count=data.count;
      masteredCount=data.mastered_count;
      ownedCount=data.owned_count;
      if(!progressKnown && ['mastered','missing'].includes(progressFilter))progressFilter='all';
      if(query.keyword!==keyword || query.category!==type || query.progress!==progressFilter)return load();
      page=data.page;
      total=data.total;
      cards=page ? [...cards,...data.items] : data.items;
    }catch(e){
      if(request===listRequest)error=String(e?.message||e).slice(0,230);
    }finally{
      if(request===listRequest){loading=false;opening=false;}
    }
  }
  onMount(()=>{
    load();
    return ()=>{++listRequest;++detailRequest;clearTimeout(timer);release(revision);};
  });
</script>
{#snippet categoryMark(category)}
  <span class="db-placeholder" aria-hidden="true">
    <svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round">
      <path d={categoryMarks[category] ?? 'M24 5 43 24 24 43 5 24Z M24 16 32 24 24 32 16 24Z'}/>
    </svg>
  </span>
{/snippet}

<div class="db-page">
  <div class="db-toolbar">
    <input class="db-search" placeholder="Рыба, руда, оружие, локация…" aria-label="Поиск предметов" maxlength="1024" bind:value={keyword} oninput={()=>resetResults(140)}/>
    <select bind:value={type} onchange={()=>{resetResults();progressFilter='all';}} aria-label="Категория">{#each types as entry}<option value={entry[0]}>{entry[1]}</option>{/each}</select>
    <select bind:value={progressFilter} onchange={()=>resetResults()} aria-label="Мастерство и наличие">
      <option value="all">Все предметы</option><option value="owned">В наличии</option>
      <option value="mastered" disabled={!progressKnown}>С мастерством</option>
      <option value="missing" disabled={!progressKnown}>Без мастерства</option>
    </select>
    <button class="db-refresh" onclick={()=>load(true)} disabled={loading}>{loading?'Загружаю…':'⟳ Обновить справочник'}</button>
  </div>
  <div class="db-count-strip">
    <span>Показано <b>{cards.length}</b> из <b>{total}</b></span>
    {#if synced}<span>В наличии <b>{ownedCount}</b></span>{/if}
    {#if progressKnown}<span>Освоено <b>{masteredCount}</b></span>
    {:else if !loading && count}<span>Нет данных об освоении</span>{/if}
  </div>
  {#if error}<div class="db-message db-error">{error} <button onclick={()=>load(false,0,true)} disabled={loading}>Повторить</button></div>{/if}
  {#if failed.length}<div class="db-message">Некоторые разделы WFCD временно недоступны: {failed.join(', ')}. Доступные данные показаны без подмены.</div>{/if}
  {#if loading && !count}<div class="db-message">Получаю общедоступный каталог WFCD. Первое открытие может занять некоторое время…</div>{/if}
  <div class="db-layout">
    <div class="db-grid" bind:this={grid}>
      {#each cards as row (row.ref)}
        <button class="db-tile" class:db-active={selectedRef===row.ref} class:db-prime={row.prime}
          aria-pressed={selectedRef===row.ref} onclick={()=>selectItem(row.ref)}>
          <span class="db-art">
            {#if safeImage(row.image)}<img src={safeImage(row.image)} alt="" loading="lazy"
              onerror={e=>e.currentTarget.hidden=true}/>{/if}
            {@render categoryMark(row.category)}
          </span>
          {#if row.masteryReq!=null}
            <span class="db-rank" aria-label={'Требуемый ранг мастерства '+row.masteryReq}>МР {row.masteryReq}</span>
          {/if}
          {#if row.mastered===true || row.owned===true}
            <span class="db-badges">
              {#if row.mastered===true}<span class="db-mastered" aria-label="Освоено" title="Освоено">✦</span>{/if}
              {#if row.owned===true}<span class="db-owned" aria-label="В наличии" title="В наличии">✓</span>{/if}
            </span>
          {/if}
          <span class="db-tile-body">
            <strong title={title(row)}>{title(row)}</strong>
            <small>{labels.get(row.category)||row.category}</small>
          </span>
        </button>
      {:else}
        {#if !loading}<div class="db-message">По выбранным фильтрам предметов нет.</div>{/if}
      {/each}
      {#if cards.length<total}
        <button class="db-more" disabled={loading} onclick={()=>load(false,page+1)}>Показать ещё {Math.min(72,total-cards.length)} ↓</button>
      {/if}
    </div>
    {#key selectedRef}
    <aside class="db-details">
      {#if selected}
        <div class="db-detail-top"><span class="db-detail-icon">
          {#key selected.ref}
            {#if safeImage(selected.image)}
              <img src={safeImage(selected.image)} alt="" onerror={e=>e.currentTarget.hidden=true}/>
            {/if}
            {@render categoryMark(selected.category)}
          {/key}
        </span><span><small>{labels.get(selected.category)||selected.category}</small>
          <h2>{title(selected)}</h2>
          {#if selected.masteryReq!=null}<b class="db-mr" title="Требуемый ранг мастерства">МР {selected.masteryReq}</b>{/if}</span></div>
        {#if !selected.guide_source && (selected.mastered!=null || selected.owned!=null)}
          <div class="db-detail-progress">
            {#if selected.mastered!=null}<span>{selected.mastered?'✦ Освоено':'Ещё не освоено'}</span>{/if}
            {#if selected.owned!=null}<span>{selected.owned?'✓ В наличии':'Нет в инвентаре'}</span>{/if}
          </div>
        {/if}
        {#if selected.criticalChance!=null || selected.criticalMultiplier!=null || selected.statusChance!=null}
          <div class="db-section db-weapon-stats">
            {#if selected.criticalChance!=null}<span>Крит. шанс <strong>{number.format(selected.criticalChance*100)}%</strong></span>{/if}
            {#if selected.criticalMultiplier!=null}<span>Крит. множитель <strong>×{number.format(selected.criticalMultiplier)}</strong></span>{/if}
            {#if selected.statusChance!=null}<span>Шанс статуса <strong>{number.format(selected.statusChance*100)}%</strong></span>{/if}
          </div>
        {/if}
        {#if description}<div class="db-section"><small>ОПИСАНИЕ</small><p>{description}</p></div>{/if}
        {#if selected.guide_source}
          <div class="db-section">
            <small>ГДЕ И КАК ДОБЫТЬ</small><strong>{selected.zone}</strong>
            <p>{selected.category==='Fish'?'Место ловли':'Месторождение'}: {selected.habitat}</p>
            <p>{selected.category==='Fish'?'Фаза / погода':'Время'}: {selected.phase}</p>
            {#if selected.category==='Fish'}<p>Приманка: {selected.bait}</p>{/if}
            <p>Инструмент: {selected.equipment}</p>
            {#if selected.refinement}<p>Переработка: {selected.refinement}</p>{/if}
            {#if selected.rarity}<p>Редкость: {selected.rarity}</p>{/if}
          </div>
        {:else}
          {#if selected.acquisition}
            <div class="db-section"><small>ГДЕ ПОЛУЧИТЬ</small>
              {#each selected.acquisition.split('\n') as line}
                {@const split=line.indexOf(' — ')}
                {#if split>0}
                  <p class="db-source"><span>{line.slice(0,split)}</span><RelicSources text={line.slice(split+3)}/></p>
                {:else}<p><RelicSources text={line}/></p>{/if}
              {/each}
            </div>
          {/if}
        {/if}
        {#if ['Fish','Ores','Gems'].includes(selected.category)}
          <div class="db-overlay-actions">
            <button onclick={async()=>{
              const r=await window.tenno.showGameInfo({
                kind:'resource',category:selected.category,name:title(selected),name_en:selected.name,
                zone:selected.zone,habitat:selected.habitat,phase:selected.phase,
                bait:selected.bait,equipment:selected.equipment,rarity:selected.rarity
              });
              if(!r?.ok)error=r?.error||'Не удалось открыть оверлей';
            }}>◇ Открыть справку поверх игры</button>
            <button onclick={()=>window.tenno.closeGameInfo()}>Скрыть</button>
          </div>
        {/if}
        <div class="db-links"><a href={selected.wiki} target="_blank" rel="noreferrer">WIKI ↗</a>{#if selected.guide_source}<a href={selected.guide_source} target="_blank" rel="noreferrer">СПОСОБ ДОБЫЧИ ↗</a>{/if}{#if selected.market}<a href={selected.market} target="_blank" rel="noreferrer">WFM ↗</a>{:else}<span title="Для этого предмета нет подтверждённой карточки торговли на WFM">WFM недоступен</span>{/if}</div>
      {:else if selectedRef}<div class="db-empty">Загружаю сведения о предмете…</div>
      {:else}<div class="db-empty"><span>◇</span><strong>Выбери предмет</strong><p>Описание, получение и ссылки появятся здесь.</p></div>{/if}
    </aside>
    {/key}
  </div>
</div>
