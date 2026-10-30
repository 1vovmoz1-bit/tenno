<script>
  import {onMount} from 'svelte';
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
  const types=[['all','Все'],['Warframes','Варфреймы'],['Primary','Основное'],
    ['Secondary','Вторичное'],['Melee','Ближний бой'],['Arch-Gun','Арч-пушки'],
    ['Arch-Melee','Арч-ближнее'],['Archwing','Арчвинги'],['SentinelWeapons','Оружие стражей'],
    ['Fish','Рыба'],['Ores','Руда'],['Gems','Самоцветы']];
  const safeImage=key=>typeof key==='string' && /^[a-zA-Z0-9_/.-]{1,220}$/.test(key) &&
    !key.includes('..') && /\.(png|jpe?g|webp)$/i.test(key)
      ? 'tenno-image://asset/item?scope=database&key='+encodeURIComponent(key) : '';
  let filtered=$derived(items.filter(x=>(type==='all'||x.category===type) &&
    (progressFilter==='all'||(progressFilter==='mastered'&&x.mastered===true)||
      (progressFilter==='missing'&&progressKnown&&x.mastered===false)||
      (progressFilter==='owned'&&x.owned===true)) &&
    (!keyword||[x.name,x.search_alias,x.zone,x.habitat].some(v=>String(v||'').toLocaleLowerCase().includes(keyword.trim().toLocaleLowerCase())))));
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
  <header class="db-heading">
    <div><span class="db-eyebrow">АРХИВ ТЕННО · СПРАВОЧНИК</span><h2>Предметы Warframe</h2><p>Варфреймы, оружие, рыба, руда и самоцветы · способы получения</p></div>
    <button class="db-refresh" onclick={()=>load(true)} disabled={loading}>{loading?'Загружаю…':'⟳ Обновить справочник'}</button>
  </header>
  <div class="db-summary">
    <div><span>ПРЕДМЕТОВ</span><strong>{items.length||'—'}</strong></div>
    <div><span>СНАРЯЖЕНИЕ</span><strong>{ownedCount}</strong></div>
    <div><span>С МАСТЕРСТВОМ</span><strong>{progressKnown?masteredCount:'—'}</strong></div>
    <div class="db-summary-note">{#if progressKnown}◆ Мастерство снаряжения проверено по XPInfo. Рыба и минералы не требуют мастерства.{:else}◇ Мастерство неизвестно. Для значков нужна новая синхронизация с XPInfo.{/if}</div>
  </div>
  <div class="db-toolbar">
    <input class="db-search" placeholder="Рыба, руда, оружие, локация…" aria-label="Поиск предметов" bind:value={keyword} oninput={()=>visible=72}/>
    <select bind:value={type} onchange={()=>{visible=72;progressFilter='all';}} aria-label="Категория">{#each types as entry}<option value={entry[0]}>{entry[1]}</option>{/each}</select>
    <select bind:value={progressFilter} onchange={()=>visible=72} aria-label="Мастерство и наличие">
      <option value="all">Все предметы</option><option value="owned">В наличии</option>
      <option value="mastered" disabled={!progressKnown}>С мастерством</option>
      <option value="missing" disabled={!progressKnown}>Без мастерства</option>
    </select>
  </div>
  {#if error}<div class="db-message db-error">{error} <button onclick={()=>load()}>Повторить</button></div>{/if}
  {#if failed.length}<div class="db-message">Некоторые разделы WFCD временно недоступны: {failed.join(', ')}. Доступные данные показаны без подмены.</div>{/if}
  {#if loading && !items.length}<div class="db-message">Получаю общедоступный каталог WFCD. Первое открытие может занять некоторое время…</div>{/if}
  <div class="db-counter">Показано {cards.length} из {filtered.length} · {synced?'Последний игровой снимок: '+synced:'Инвентарь не синхронизирован'}</div>
  <div class="db-layout">
    <div class="db-grid">
      {#each cards as row (row.ref)}
        <button class="db-tile" class:db-active={selected?.ref===row.ref} onclick={()=>selected=row}>
          <span class="db-art">{#if safeImage(row.image)}<img src={safeImage(row.image)} alt="" loading="lazy"/>{:else}<span>◇</span>{/if}</span>
          <span class="db-tile-body"><strong>{row.name}</strong><small>{types.find(x=>x[0]===row.category)?.[1]||row.category}{row.prime?' · PRIME':''}</small>
            <span class="db-badges">{#if row.mastered===true}<span class="db-mastered" title="Мастерство подтверждено опытом XPInfo">✦ Мастерство</span>{:else if !progressKnown && !row.guide_source}<span class="db-unknown" title="Нет истории XPInfo">◇ Неизвестно</span>{/if}{#if row.owned===true}<span class="db-owned">✓ В наличии</span>{/if}</span>
          </span>
        </button>
      {:else}
        {#if !loading}<div class="db-message">По выбранным фильтрам предметов нет.</div>{/if}
      {/each}
    </div>
    <aside class="db-details">
      {#if selected}
        <div class="db-detail-top"><span class="db-detail-icon">{#if safeImage(selected.image)}<img src={safeImage(selected.image)} alt=""/>{:else}◇{/if}</span><span><small>АРХИВ ПРЕДМЕТОВ</small><h2>{selected.name}</h2><p>{types.find(x=>x[0]===selected.category)?.[1]||selected.category}</p></span></div>
        {#if !selected.guide_source}<div class="db-detail-progress"><span>{selected.mastered===true?'✦ Мастерство подтверждено':progressKnown?'○ Ещё не получено мастерство':'◇ Мастерство неизвестно'}</span><span>{selected.owned===true?'✓ В наличии':selected.owned===false?'Нет в текущем инвентаре':'Наличие неизвестно'}</span></div>{/if}
        {#if selected.masteryReq!==null}<div class="db-section"><small>ТРЕБОВАНИЕ МАСТЕРСТВА</small><strong>Ранг {selected.masteryReq}</strong></div>{/if}
        {#if selected.description}<div class="db-section"><small>ОПИСАНИЕ</small><p>{selected.description}</p></div>{/if}
        {#if selected.guide_source}
          <div class="db-section">
            <small>ГДЕ И КАК ДОБЫТЬ</small><strong>{selected.zone}</strong>
            <p>{selected.category==='Fish'?'Место ловли':'Месторождение'}: {selected.habitat}</p>
            <p>{selected.category==='Fish'?'Фаза / погода':'Время'}: {selected.phase}</p>
            {#if selected.category==='Fish'}<p>Приманка: {selected.bait}</p>{/if}
            <p>Инструмент: {selected.equipment}</p>
            {#if selected.rarity}<p>Редкость: {selected.rarity}</p>{/if}
          </div>
        {:else}
          <div class="db-section"><small>ГДЕ ПОЛУЧИТЬ</small><p>{selected.acquisition}</p><span class="db-hint">Подробные условия выпадения проверяй на Wiki.</span></div>
        {/if}
        {#if selected.criticalChance!==null || selected.criticalMultiplier!==null || selected.statusChance!==null}
          <div class="db-section db-weapon-stats"><small>ХАРАКТЕРИСТИКИ</small>
            {#if selected.criticalChance!==null}<span>Крит. шанс <strong>{(selected.criticalChance*100).toFixed(1)}%</strong></span>{/if}
            {#if selected.criticalMultiplier!==null}<span>Крит. множитель <strong>×{selected.criticalMultiplier}</strong></span>{/if}
            {#if selected.statusChance!==null}<span>Шанс статуса <strong>{(selected.statusChance*100).toFixed(1)}%</strong></span>{/if}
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
<style>
.db-page{color:#e3e8e9;max-width:1640px;margin:0 auto}.db-heading{display:flex;align-items:center;justify-content:space-between;gap:16px;margin:6px 0 17px}.db-eyebrow,.db-section small,.db-detail-top small{color:#d6ae70;font-size:10px;letter-spacing:1.5px}.db-heading h2{font:600 30px/1.2 Georgia,serif;color:#f3dfbd;margin:5px 0}.db-heading p{color:#94a8b2;font-size:12px;margin:0}.db-refresh,.db-more{background:#2e281e;color:#f8d69d;border:1px solid #b28b56;border-radius:4px;padding:10px 14px;white-space:nowrap}.db-refresh:disabled{opacity:.5}.db-summary{display:grid;grid-template-columns:130px 130px 170px minmax(180px,1fr);background:linear-gradient(115deg,#14232c,#0c1921);border:1px solid #695437;border-radius:6px;padding:12px 15px;gap:13px;margin-bottom:13px}.db-summary>div:not(:last-child){display:flex;flex-direction:column;gap:4px;border-right:1px solid #5a4935}.db-summary span{color:#d6b680;font-size:9px;letter-spacing:1.2px}.db-summary strong{font-size:24px;color:#f4dfbc}.db-summary-note{font-size:11px;line-height:1.5;color:#acbbc0;align-self:center}.db-toolbar{display:flex;gap:8px;margin-bottom:10px;flex-wrap:wrap}.db-toolbar input,.db-toolbar select{background:#101e27;border:1px solid #415363;color:#e7e8e4;padding:11px;border-radius:4px;font-size:12px}.db-search{flex:1 1 220px}.db-toolbar select{flex:0 1 175px;min-width:135px}.db-counter{color:#8499a5;font-size:11px;margin:8px 0 12px}.db-layout{display:grid;grid-template-columns:minmax(0,1fr) 275px;align-items:start;gap:13px}.db-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(185px,1fr));gap:9px;min-width:0}.db-tile{min-width:0;min-height:104px;display:flex;align-items:center;text-align:left;gap:9px;padding:9px;background:linear-gradient(140deg,#142631,#0b1821);border:1px solid #314553;border-radius:5px;color:#e9e4d9;transition:border-color .17s,background .17s}.db-tile:hover,.db-tile.db-active{border-color:#c89c5d;background:linear-gradient(140deg,#2a2c2a,#121c23)}.db-art{flex:none;width:58px;height:66px;display:flex;align-items:center;justify-content:center;overflow:hidden;background:radial-gradient(ellipse,#273941,#0c1821);border:1px solid #594e3c;border-radius:4px;color:#c9a56c;font-size:25px}.db-art img{max-width:100%;max-height:100%;object-fit:contain}.db-tile-body{display:flex;min-width:0;flex-direction:column;gap:5px}.db-tile-body strong{font-size:12px;line-height:1.3;overflow-wrap:anywhere}.db-tile-body small{font-size:10px;color:#93a9b3}.db-badges{display:flex;gap:4px;flex-wrap:wrap}.db-badges span{font-size:9px;border-radius:3px;padding:3px 4px}.db-mastered{background:#56442a;color:#ffdc98;border:1px solid #9c7743}.db-owned{color:#b4d9b6;border:1px solid #486f58;background:#1b3329}.db-unknown{color:#81929a}.db-details{background:linear-gradient(165deg,#172830,#0a1721);border:1px solid #765a36;border-radius:6px;padding:16px;position:sticky;top:0}.db-detail-top{display:flex;align-items:center;gap:11px}.db-detail-icon{display:flex;align-items:center;justify-content:center;flex:none;width:70px;height:70px;border:1px solid #745e41;background:#13232d}.db-detail-icon img{max-width:100%;max-height:100%;object-fit:contain}.db-detail-top h2{font:600 19px/1.25 Georgia,serif;color:#f4d9ac;margin:7px 0 4px;overflow-wrap:anywhere}.db-detail-top p{font-size:10px;color:#90a2ae;margin:0}.db-detail-progress{border-top:1px solid #4c4437;border-bottom:1px solid #4c4437;margin:15px 0;display:flex;flex-wrap:wrap;gap:7px;padding:12px 0}.db-detail-progress span{font-size:11px;color:#d6b882}.db-section{margin:14px 0;display:flex;flex-direction:column;gap:8px}.db-section strong{font-size:13px;color:#e9d5b4}.db-section p{font-size:12px;color:#bdc8cd;line-height:1.55;margin:0;overflow-wrap:anywhere}.db-hint{font-size:10px;color:#829aa7}.db-links{display:flex;gap:8px;flex-wrap:wrap;margin-top:18px}.db-links a,.db-links span{font-size:11px;border:1px solid #a98451;padding:9px 12px;border-radius:4px;text-decoration:none;color:#f4ce8d;background:#29291f}.db-links span{border-color:#3d4d53;background:#14212b;color:#8797a0}.db-empty{min-height:250px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:12px;color:#9babb3}.db-empty>span{font-size:46px;color:#ad854f}.db-empty strong{color:#d9bf92}.db-empty p{font-size:12px;margin:0}.db-message{padding:16px;border:1px solid #5c5346;background:#172630;color:#b7c5c9;margin:9px 0;border-radius:4px;font-size:12px}.db-error{color:#f6a5a5}.db-more{display:block;margin:16px auto 25px}@media(max-width:1180px){.db-layout{grid-template-columns:minmax(0,1fr)}.db-details{position:static;grid-row:1}.db-summary{grid-template-columns:repeat(3,1fr)}.db-summary-note{grid-column:1/-1}}@media(max-width:740px){.db-heading{flex-wrap:wrap}.db-summary{grid-template-columns:repeat(3,minmax(0,1fr))}.db-summary>div:not(:last-child){min-width:0}.db-summary strong{font-size:19px}}
.db-weapon-stats span{display:flex;justify-content:space-between;gap:12px;font-size:11px;color:#b8c9cd}.db-weapon-stats span strong{font-size:11px;color:#f2d2a2}

.db-overlay-actions{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}.db-overlay-actions button{border:1px solid #a98451;background:#302b21;color:#f4ce8d;border-radius:4px;padding:10px;font:600 12px 'Segoe UI',sans-serif;cursor:pointer}.db-overlay-actions button:hover{background:#433825}
</style>
