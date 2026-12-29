<script>
  import {onMount} from 'svelte';
  import {sanitizeModCardText as cleanText} from './mod-card-theme.mjs';
  import {categories as types, catalogImage as safeImage, searchCatalog} from './catalog-search.mjs';
  let items=$state([]);
  let failed=$state([]);
  let loading=$state(false);
  let error=$state('');
  let progressKnown=$state(false);
  let synced=$state('');
  let keyword=$state('');
  let type=$state('all');
  let progressFilter=$state('all');
  let visible=$state(72);
  const labels=new Map(types);
  const number=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2});
  const title=row=>row.name_ru || row.search_alias || row.name;
  let selectedRef=$state(null);
  let grid;
  let filtered=$derived(searchCatalog(items, keyword, type).filter(x=>
    progressFilter==='all'||(progressFilter==='mastered'&&x.mastered===true)||
      (progressFilter==='missing'&&progressKnown&&x.mastered===false)||
      (progressFilter==='owned'&&x.owned===true)));
  let cards=$derived(filtered.slice(0,visible));
  let selected=$derived(cards.find(x=>x.ref===selectedRef));
  let description=$derived(cleanText(selected?.description_ru ||
    (/[а-яё]/i.test(selected?.description || '') ? selected.description : '')));
  function resetResults(){
    visible=72;
    selectedRef=null;
    if(grid)grid.scrollTop=0;
  }
  let masteredCount=$derived(items.filter(x=>x.mastered===true).length);
  let ownedCount=$derived(items.filter(x=>x.owned===true).length);
  async function load(refresh=false){
    if(loading)return;
    loading=true;error='';
    try{
      if(!window.tenno?.call)throw new Error('База доступна в Electron.');
      const result=await window.tenno.call('item_database',{refresh});
      if(!result?.ok)throw new Error(result?.error||'Не удалось прочитать справочник');
      items=result.data?.items||[];
      failed=result.data?.failed||[];
      progressKnown=result.data?.progress_known===true;
      synced=result.data?.synced||'';
      if(!progressKnown && ['mastered','missing'].includes(progressFilter))progressFilter='all';
    }catch(e){error=String(e?.message||e).slice(0,230);}
    finally{loading=false;}
  }
  onMount(()=>{load();});
</script>
<div class="db-page">
  <div class="db-toolbar">
    <input class="db-search" placeholder="Рыба, руда, оружие, локация…" aria-label="Поиск предметов" bind:value={keyword} oninput={resetResults}/>
    <select bind:value={type} onchange={()=>{resetResults();progressFilter='all';}} aria-label="Категория">{#each types as entry}<option value={entry[0]}>{entry[1]}</option>{/each}</select>
    <select bind:value={progressFilter} onchange={resetResults} aria-label="Мастерство и наличие">
      <option value="all">Все предметы</option><option value="owned">В наличии</option>
      <option value="mastered" disabled={!progressKnown}>С мастерством</option>
      <option value="missing" disabled={!progressKnown}>Без мастерства</option>
    </select>
    <button class="db-refresh" onclick={()=>load(true)} disabled={loading}>{loading?'Загружаю…':'⟳ Обновить справочник'}</button>
  </div>
  <div class="db-count-strip">
    <span>Показано <b>{cards.length}</b> из <b>{filtered.length}</b></span>
    {#if synced}<span>В наличии <b>{ownedCount}</b></span>{/if}
    {#if progressKnown}<span>Освоено <b>{masteredCount}</b></span>
    {:else if !loading && items.length}<span>Нет данных об освоении</span>{/if}
  </div>
  {#if error}<div class="db-message db-error">{error} <button onclick={()=>load()}>Повторить</button></div>{/if}
  {#if failed.length}<div class="db-message">Некоторые разделы WFCD временно недоступны: {failed.join(', ')}. Доступные данные показаны без подмены.</div>{/if}
  {#if loading && !items.length}<div class="db-message">Получаю общедоступный каталог WFCD. Первое открытие может занять некоторое время…</div>{/if}
  <div class="db-layout">
    <div class="db-grid" bind:this={grid}>
      {#each cards as row (row.ref)}
        <button class="db-tile" class:db-active={selectedRef===row.ref} class:db-prime={row.prime}
          aria-pressed={selectedRef===row.ref} onclick={()=>selectedRef=row.ref}>
          <span class="db-art">
            {#if safeImage(row.image)}<img src={safeImage(row.image)} alt="" loading="lazy"
              onerror={e=>e.currentTarget.hidden=true}/>{/if}
            <span class="db-placeholder" aria-hidden="true">◇</span>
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
      {#if cards.length<filtered.length}
        <button class="db-more" onclick={()=>visible+=72}>Показать ещё {Math.min(72,filtered.length-cards.length)} ↓</button>
      {/if}
    </div>
    {#key selectedRef}
    <aside class="db-details">
      {#if selected}
        <div class="db-detail-top"><span class="db-detail-icon">{#if safeImage(selected.image)}<img src={safeImage(selected.image)} alt=""/>{:else}◇{/if}</span><span><small>{labels.get(selected.category)||selected.category}</small>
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
                  <p class="db-source"><span>{line.slice(0,split)}</span>{line.slice(split+3)}</p>
                {:else}<p>{line}</p>{/if}
              {/each}
            </div>
          {/if}
        {/if}
        {#if ['Fish','Ores','Gems'].includes(selected.category)}
          <div class="db-overlay-actions">
            <button onclick={async()=>{const r=await window.tenno.showGameInfo({kind:'resource',category:selected.category,name:selected.name,zone:selected.zone,habitat:selected.habitat,phase:selected.phase,bait:selected.bait,equipment:selected.equipment,rarity:selected.rarity});if(!r?.ok)error=r?.error||'Не удалось открыть оверлей';}}>◇ Открыть справку поверх игры</button>
            <button onclick={()=>window.tenno.closeGameInfo()}>Скрыть</button>
          </div>
        {/if}
        <div class="db-links"><a href={selected.wiki} target="_blank" rel="noreferrer">WIKI ↗</a>{#if selected.guide_source}<a href={selected.guide_source} target="_blank" rel="noreferrer">СПОСОБ ДОБЫЧИ ↗</a>{/if}{#if selected.market}<a href={selected.market} target="_blank" rel="noreferrer">WFM ↗</a>{:else}<span title="Для этого предмета нет подтверждённой карточки торговли на WFM">WFM недоступен</span>{/if}</div>
      {:else}<div class="db-empty"><span>◇</span><strong>Выбери предмет</strong><p>Описание, получение и ссылки появятся здесь.</p></div>{/if}
    </aside>
    {/key}
  </div>
</div>
