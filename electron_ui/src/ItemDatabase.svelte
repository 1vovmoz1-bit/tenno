<script>
  import {onMount} from 'svelte';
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
  let selected=$state(null);
  let filtered=$derived(searchCatalog(items, keyword, type).filter(x=>
    progressFilter==='all'||(progressFilter==='mastered'&&x.mastered===true)||
      (progressFilter==='missing'&&progressKnown&&x.mastered===false)||
      (progressFilter==='owned'&&x.owned===true)));
  let cards=$derived(filtered.slice(0,visible));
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
      if(selected)selected=items.find(x=>x.ref===selected.ref)||null;
      visible=72;
    }catch(e){error=String(e?.message||e).slice(0,230);}
    finally{loading=false;}
  }
  onMount(()=>{load();});
</script>
<div class="db-page">
  <div class="db-toolbar">
    <input class="db-search" placeholder="Рыба, руда, оружие, локация…" aria-label="Поиск предметов" bind:value={keyword} oninput={()=>visible=72}/>
    <select bind:value={type} onchange={()=>{visible=72;progressFilter='all';}} aria-label="Категория">{#each types as entry}<option value={entry[0]}>{entry[1]}</option>{/each}</select>
    <select bind:value={progressFilter} onchange={()=>visible=72} aria-label="Мастерство и наличие">
      <option value="all">Все предметы</option><option value="owned">В наличии</option>
      <option value="mastered" disabled={!progressKnown}>С мастерством</option>
      <option value="missing" disabled={!progressKnown}>Без мастерства</option>
    </select>
    <button class="db-refresh" onclick={()=>load(true)} disabled={loading}>{loading?'Загружаю…':'⟳ Обновить справочник'}</button>
  </div>
  <div class="db-count-strip">
    <span>Показано <b>{cards.length}</b> из <b>{filtered.length}</b></span>
    <span>В каталоге <b>{items.length}</b></span><span>В наличии <b>{ownedCount}</b></span>
    <span title="Мастерство снаряжения по XPInfo; рыба и минералы не требуют мастерства">С мастерством <b>{progressKnown?masteredCount:'—'}</b></span>
    <span>{synced?'Снимок · '+synced:'Инвентарь не синхронизирован'}</span>
  </div>
  {#if error}<div class="db-message db-error">{error} <button onclick={()=>load()}>Повторить</button></div>{/if}
  {#if failed.length}<div class="db-message">Некоторые разделы WFCD временно недоступны: {failed.join(', ')}. Доступные данные показаны без подмены.</div>{/if}
  {#if loading && !items.length}<div class="db-message">Получаю общедоступный каталог WFCD. Первое открытие может занять некоторое время…</div>{/if}
  <div class="db-layout">
    <div class="db-grid">
      {#each cards as row (row.ref)}
        <button class="db-tile" class:db-active={selected?.ref===row.ref} aria-pressed={selected?.ref===row.ref} onclick={()=>selected=row}>
          <span class="db-art">{#if safeImage(row.image)}<img src={safeImage(row.image)} alt="" loading="lazy"/>{:else}<span>◇</span>{/if}</span>
          <span class="db-tile-body"><strong title={row.name_ru||row.name}>{row.name_ru||row.name}</strong><small>{types.find(x=>x[0]===row.category)?.[1]||row.category}{row.prime?' · PRIME':''}</small>
            <span class="db-badges">{#if row.mastered===true}<span class="db-mastered" title="Мастерство подтверждено опытом XPInfo">✦ Мастерство</span>{:else if !progressKnown && !row.guide_source}<span class="db-unknown" title="Нет истории XPInfo">◇ Неизвестно</span>{/if}{#if row.owned===true}<span class="db-owned">✓ В наличии</span>{/if}</span>
          </span>
        </button>
      {:else}
        {#if !loading}<div class="db-message">По выбранным фильтрам предметов нет.</div>{/if}
      {/each}
    </div>
    <aside class="db-details">
      {#if selected}
        <div class="db-detail-top"><span class="db-detail-icon">{#if safeImage(selected.image)}<img src={safeImage(selected.image)} alt=""/>{:else}◇{/if}</span><span><small>АРХИВ ПРЕДМЕТОВ</small><h2>{selected.name_ru || selected.name}</h2>{#if selected.name_ru && selected.name_ru!==selected.name}<p>{selected.name}</p>{/if}<p>{types.find(x=>x[0]===selected.category)?.[1]||selected.category}</p></span></div>
        {#if !selected.guide_source}<div class="db-detail-progress"><span>{selected.mastered===true?'✦ Мастерство подтверждено':progressKnown?'○ Ещё не получено мастерство':'◇ Мастерство неизвестно'}</span><span>{selected.owned===true?'✓ В наличии':selected.owned===false?'Нет в текущем инвентаре':'Наличие неизвестно'}</span></div>{/if}
        {#if selected.masteryReq!=null}<div class="db-section"><small>ТРЕБОВАНИЕ МАСТЕРСТВА</small><strong>Ранг {selected.masteryReq}</strong></div>{/if}
        {#if selected.description}<div class="db-section"><small>ОПИСАНИЕ</small><p>{selected.description}</p></div>{/if}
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
              {#each selected.acquisition.split('\n') as line}<p>{line}</p>{/each}
            </div>
          {/if}
        {/if}
        {#if selected.criticalChance!=null || selected.criticalMultiplier!=null || selected.statusChance!=null}
          <div class="db-section db-weapon-stats"><small>ХАРАКТЕРИСТИКИ</small>
            {#if selected.criticalChance!=null}<span>Крит. шанс <strong>{(selected.criticalChance*100).toFixed(1)}%</strong></span>{/if}
            {#if selected.criticalMultiplier!=null}<span>Крит. множитель <strong>×{selected.criticalMultiplier}</strong></span>{/if}
            {#if selected.statusChance!=null}<span>Шанс статуса <strong>{(selected.statusChance*100).toFixed(1)}%</strong></span>{/if}
          </div>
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
  </div>
  {#if cards.length<filtered.length}<button class="db-more" onclick={()=>visible+=72}>Показать ещё 72 ↓</button>{/if}
</div>
