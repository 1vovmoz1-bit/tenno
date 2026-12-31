<script>
  import {catalogImage} from '../../catalog-search.mjs';
  import {modFramePresentation} from '../../mod-card-theme.mjs';
  import {categoryName, collectionName} from '../collection-crafting/labels.mjs';
  import RankPicker from './RankPicker.svelte';
  import RankPips from './RankPips.svelte';

  let ranks=$state({});
  let {replacing, onswap, mode, gear, part, selected, draft, loading, inspect, options, filtered, onmode, onadd, onrefresh,
       query=$bindable(), limit=$bindable(), input=$bindable(), shelf=$bindable()}=$props();
  const full=$derived(mode==='equipment' ? !replacing && draft.equipment.length>=16 :
    gear?.slots.length>=16 && gear.slots.every(slot=>slot.id));

  // Follow the same copy allocation as the grid. Prefer the selected slot for duplicates.
  const assigned=$derived.by(()=>{
    const map=new Map();
    gear?.slots.forEach((slot,i)=>{
      if(slot.id && (!map.has(slot.id) || slot===selected)) map.set(slot.id,{slot,row:part.slots[i]});
    });
    return map;
  });
  function availability(item, entry) {
    if(item.kind==='equipment')return {text:categoryName(item.category)};
    if(entry) {
      const {slot,row}=entry;
      if(row.status==='ready')return {state:'ready',text:'Готово · ранг '+slot.rank};
      if(row.status==='upgrade')return {state:'upgrade',text:'Ранг '+row.ownedRank+' → '+slot.rank};
      if(row.status==='missing')return {state:'missing',text:row.platinum==null?'Нет нужной копии':'Нет · '+row.platinum+' пл.'};
      return {text:'Статус неизвестен'};
    }
    if(!Array.isArray(item.stacks))return {text:metals[modFramePresentation(item).rarity] ?? 'Нет снимка'};
    const count=item.stacks.reduce((sum,stack)=>sum+stack.quantity,0);
    if(item.stacks_complete===false)return count ? {state:'ready',text:'В наличии · ≥ '+count+' шт.'} : {text:'Нет данных'};
    return count ? {state:'ready',text:'В наличии · '+count+' шт.'} : {state:'missing',text:'Нет в запасе'};
  }
  function resetResults() {
    limit=40;
    shelf?.scrollTo(0,0);
  }
  const metals={common:'Обычный',uncommon:'Необычный',rare:'Редкий',legendary:'Легендарный'};
</script>

<section class="catalog" aria-label="Библиотека снаряжения и модов">
  <div class="modes" role="group" aria-label="Раздел библиотеки">
    <button aria-pressed={mode==='equipment'} onclick={()=>onmode('equipment')}>Снаряжение</button>
    <button aria-pressed={mode==='mod'} disabled={!gear} onclick={()=>onmode('mod')}>Моды</button>
  </div>
  {#if gear && mode==='equipment'}
    <button class="next" aria-pressed={replacing} onclick={onswap}>{replacing?'Отменить замену':'Заменить текущее снаряжение'}</button>
  {/if}
  <div class="search">
    <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6.8"/><path d="m15 15 6 6"/></svg>
    <input type="search" aria-label="Поиск RU/EN" placeholder="Поиск RU / EN" bind:this={input}
      bind:value={query} oninput={resetResults}/>
    {#if query}
      <button aria-label="Очистить поиск" onclick={()=>{query='';resetResults();input.focus();}}>×</button>
    {/if}
  </div>
  <div class="shelf" bind:this={shelf}>
    {#if loading}<p>Читаю локальный каталог…</p>
    {:else if !options.length}<p>{mode==='mod'?'Нет совместимых модов для свободного слота. Выбери другой слот.':'Нет доступного снаряжения. Обнови каталог.'}</p>
    {:else if !filtered.length}<p>Совпадений нет.</p>{/if}
    {#each filtered.slice(0,limit) as item (item.id)}
      {@const status=availability(item,assigned.get(item.id))}
      {@const rarity=item.kind==='mod'?modFramePresentation({...item,game_ref:item.id}).rarity:'equipment'}
      {@const title=collectionName(item)}
      {@const rank=Math.min(ranks[item.id] ?? 0,item.max_rank ?? 0)}
      <div class="entry">
      <button class="choice" use:inspect={{key:item.kind==='mod' && item.id+'|'+rank,read:()=>({mod:item,rank})}} draggable={mode==='mod'} ondragstart={event=>{
        event.dataTransfer.setData('application/x-tenno-mod',item.id);
        event.dataTransfer.setData('application/x-tenno-rank',String(rank));
      }} data-rarity={rarity} data-state={status.state}
        class:active={item.id===selected?.id} disabled={full} onclick={()=>onadd(item,rank)}
        title={item.kind==='mod'?undefined:[title,item.name_en!==title && item.name_en,metals[rarity],item.max_rank!=null && 'Предел ранга '+item.max_rank].filter(Boolean).join(' · ')}
        aria-label={(replacing?'Заменить на ':'Добавить ')+title+' · '+status.text}>
        <span class="portrait" aria-hidden="true">
          {#if catalogImage(item.image)}
            <img draggable="false" src={catalogImage(item.image)} alt="" loading="lazy" onerror={e=>e.currentTarget.hidden=true}/>
          {/if}
          <span>◇</span>
        </span>
        <span class="legend">
          <span class="name">{title}</span>
          <small>
            {#if status.state}
              <svg viewBox="0 0 16 16" aria-hidden="true">
                {#if status.state==='ready'}<path d="m2 8 4 4 8-8"/>
                {:else if status.state==='upgrade'}<path d="m3 8 5-5 5 5 M8 3v11"/>
                {:else}<path d="m8 1 7 7-7 7-7-7Z M5.5 8h5"/>{/if}
              </svg>
            {/if}
            {status.text}
          </small>
        </span>
        <svg class="add" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3v14M3 10h14"/></svg>
      </button>
      {#if mode==='mod' && item.max_rank>0}
        <div class="rank-control">
          <span class="pips"><RankPips {rank} limit={item.max_rank}/></span>
          <RankPicker compact label={'Ранг · '+title} value={rank} max={item.max_rank} onchange={r=>ranks[item.id]=r}/>
        </div>
      {/if}
      </div>
    {/each}
    {#if filtered.length>limit}<button class="next" onclick={()=>limit+=40}>Показать ещё</button>{/if}
  </div>
  <button class="refresh" disabled={loading} onclick={onrefresh}>
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 6v5h-5 M4 18v-5h5 M20 11a8 8 0 0 0-14-4 M4 13a8 8 0 0 0 14 4"/></svg>
    Обновить данные
  </button>
</section>

<style>
  .catalog {
    --edge:#b09662;--gutter:12px;
    min-width:0;min-height:0;position:relative;display:flex;flex-direction:column;isolation:isolate;
    border:1px solid #857552;border-radius:4px;padding:4px var(--gutter) 0;
    background:linear-gradient(100deg,#253b3c55,transparent 11% 89%,#050d1177),
      linear-gradient(160deg,#203739ef,#0c2123ef 40%,#09191ceb);
    box-shadow:inset 0 1px 0 #f6db9c73,inset 0 0 0 3px #0a161a,inset 0 0 0 4px #7f84684d,
      inset 0 0 19px #020a0bcb,0 3px 6px #0006;
  }
  .catalog::before,.catalog::after {content:"";position:absolute;inset:-1px 0 auto;height:5px;pointer-events:none;
    background:linear-gradient(90deg,#77603d,#f2d394 8%,#ad9063 16%,#85755255 25% 75%,#ad9063 84%,#f2d394 92%,#77603d);
    clip-path:polygon(0 0,100% 0,100% 100%,89% 100%,85% 32%,15% 32%,11% 100%,0 100%)}
  .catalog::after {inset:auto 0 -1px;transform:rotate(180deg)}
  button,input {font:inherit;min-width:0;margin:0;padding:0;border:0;color:inherit;background:none;box-shadow:none}
  button {cursor:pointer;transition:background .15s,color .15s}
  button:disabled {opacity:.55;cursor:default}
  button:focus-visible {outline:1px solid var(--jade);outline-offset:-2px}
  svg {fill:none;stroke:currentColor;stroke-width:1.55;stroke-linecap:round;stroke-linejoin:round;flex:none;width:17px;height:17px}
  .modes {display:flex;align-items:stretch;min-height:42px;border-bottom:1px solid #b39c6c54}
  .modes button {position:relative;flex:1;font-size:13px;font-weight:600;color:var(--dim)}
  .modes button:first-child {flex:1.4}
  .modes button[aria-pressed=true] {color:#f5dc9e;background:linear-gradient(transparent 35%,#ceae691c)}
  .modes button[aria-pressed=true]::before {content:"";position:absolute;inset:auto 0 -1px;height:2px;
    background:linear-gradient(90deg,transparent,#d3ac67 23%,#fee8b3,#d3ac67 77%,transparent)}
  .modes button[aria-pressed=true]::after {content:"";width:6px;height:6px;position:absolute;left:50%;bottom:-4px;
    transform:translateX(-50%) rotate(45deg);background:#fce1a1;box-shadow:0 0 5px #f4cd8377}
  .search {display:flex;align-items:center;gap:8px;min-height:35px;padding:0 9px;margin:12px 0 7px;
    color:#b6b495;background:#050f12a8;border:1px solid #060f12;border-bottom-color:#6a7c72;border-radius:3px;box-shadow:inset 0 3px 6px #0007}
  .search input {width:100%;height:100%;font-size:13px;outline:none;color:var(--paper)}
  .search input::placeholder {color:#a5bab8}
  .search input::-webkit-search-cancel-button {display:none}
  .search button {font-size:19px}
  .search:focus-within {border-color:var(--jade)}
  .shelf {flex:1;overflow:auto;min-height:0;overscroll-behavior:contain;scrollbar-width:thin;scrollbar-color:#826e49 transparent;
    border-block:1px solid #050f1259;box-shadow:0 1px #ae966052}
  .shelf p {font-size:12px;color:var(--dim);line-height:1.5}
  .entry {position:relative}
  .rank-control {display:grid;grid-template-columns:minmax(0,1fr) 70px;align-items:center;gap:8px;padding:0 4px 8px}
  .pips {height:7px;max-width:125px;width:100%;justify-self:center}
  .choice {--tone:#8ca9b0;position:relative;width:100%;display:flex;align-items:center;gap:10px;text-align:left;
    padding:9px 5px;min-height:66px}
  .entry::after {content:"";position:absolute;inset:auto 1px 0;height:1px;pointer-events:none;
    background:linear-gradient(90deg,transparent,#a48a56aa 17%,#73674980 80%,transparent);box-shadow:0 1px #040d0ebf}
  .choice.active {box-shadow:inset 2px 0 var(--jade);background:linear-gradient(90deg,#498c7661,#3561532b 82%,transparent)}
  .choice:hover:not(:disabled) {background-color:#b8c2a116}
  .choice[data-rarity=common] {--tone:#c88e6b}
  .choice[data-rarity=uncommon] {--tone:#c1d4e4}
  .choice[data-rarity=rare] {--tone:#e3b759}
  .choice[data-rarity=legendary] {--tone:#d1b6ff}
  .portrait {position:relative;display:grid;place-items:center;flex:none;width:44px;height:48px;color:var(--tone);
    background:#091418;border:1px solid var(--tone);border-radius:3px;box-shadow:0 2px 4px #000b}
  .portrait::before {position:absolute;content:"";inset:1px;border:1px solid #050a0abf;pointer-events:none;z-index:1}
  .portrait::after {content:"";position:absolute;bottom:-3px;left:50%;height:5px;width:5px;transform:translateX(-50%) rotate(45deg);
    background:var(--tone);box-shadow:0 0 0 1px #202320,0 0 5px var(--tone)}
  .portrait img {width:100%;height:100%;object-fit:cover;position:absolute;inset:0;border-radius:2px}
  .portrait img:not([hidden])+span {display:none}
  .legend {min-width:0;flex:1}
  .name {display:block;overflow-wrap:anywhere;line-height:1.26;font-weight:600}
  small {margin-top:5px;display:flex;align-items:center;gap:4px;line-height:1.25;color:var(--dim);font-size:12px}
  small svg {width:12px;height:12px;stroke-width:1.8}
  [data-state=ready] small {color:var(--jade)}
  [data-state=missing] small {color:#f1af91}
  [data-state=upgrade] small {color:var(--gold)}
  .add {
    width:25px;height:25px;box-sizing:border-box;padding:4px;stroke-width:2.2;
    color:#f3d9a1;border:1px solid transparent;border-radius:3px 7px;
    background:linear-gradient(150deg,#39413b,#142428 68%) padding-box,
      linear-gradient(135deg,#9d804f,#efd7a1 23%,#695c40 57%,#c9a765) border-box;
    box-shadow:inset 0 0 0 1px #0c1517,inset 0 2px #ffe7b42e,0 2px 3px #0009;
    transition:box-shadow .14s,color .14s
  }
  .choice:is(:hover,:focus-visible):enabled .add {
    color:#082923;background:linear-gradient(#b1f4d8,#58bb9f) padding-box,linear-gradient(#ffdf9a,#869d79) border-box;
    box-shadow:inset 0 0 0 1px #193833,0 0 8px #64e7c471
  }
  .choice:enabled:active .add {transform:translateY(1px);box-shadow:inset 0 2px 4px #04201cbb}
  .refresh,.next {display:flex;gap:7px;align-items:center;justify-content:center;min-height:42px;width:100%;font-size:12px;color:var(--gold)}
  .refresh:hover:not(:disabled),.next:hover,.modes button:hover:not(:disabled) {color:#ffebbb}
  @media(max-width:1180px) {
    .catalog {--gutter:9px}
    .modes,.refresh {min-height:37px}
    .choice {gap:6px;padding:8px 3px 8px 5px;min-height:58px}
    .portrait {width:36px;height:41px}
    .legend,.modes button {font-size:12px}
    .add {width:22px;height:22px;padding:3px}
    small {font-size:11px;gap:3px;margin-top:4px}
    .search {margin:10px 0 5px}
  }
  @media(max-width:870px) {.catalog {max-height:490px}}
</style>
