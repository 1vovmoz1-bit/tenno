<script>
  import {onMount, tick} from 'svelte';
  import {categories, catalogImage, searchCatalog} from './catalog-search.mjs';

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
    position=index;expanded=true;
    await tick();details?.focus();
  }
  async function keydown(event){
    if(event.key==='Escape'){event.preventDefault();window.gameGuide.close();return;}
    if(event.altKey || event.ctrlKey || event.metaKey || event.isComposing)return;
    const target=event.target;
    if(target!==search && !list?.contains(target))return;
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
<main>
  <header><span class="brand">TENNO TRADE</span><button class="close" title="Закрыть справочник" onclick={()=>window.gameGuide.close()}>Закрыть <kbd>Esc</kbd></button></header>
  <div class="toolbar">
    <div class="search"><span aria-hidden="true">⌕</span><input bind:this={search} bind:value={query} oninput={reset} placeholder="Найти предмет…" aria-label="Найти предмет" aria-controls="matches" aria-activedescendant={shown.length?'match-'+position:undefined} role="combobox" aria-expanded="true" autocomplete="off" spellcheck="false"/></div>
    <select aria-label="Категория предметов" bind:value={category} onchange={()=>{reset();search.focus();}}>{#each categories as [value,label]}<option {value}>{label}</option>{/each}</select>
  </div>
  <div class="columns">
    <section class="matches">
      <div class="section-title">Предметы <span>{results.length>8?(start+1)+'–'+(start+shown.length)+' / '+results.length:results.length}</span></div>
      <div id="matches" role="listbox" aria-label="Результаты поиска" bind:this={list}>
        {#each shown as row,index (row.ref)}
          <button role="option" aria-selected={row===item} id={'match-'+(start+index)} tabindex="-1" class:current={row===item} onclick={()=>openDetails(start+index)}>
            <strong>{row.name_ru || row.search_alias || row.name}</strong><small>{labels.get(row.category)}</small>
          </button>
        {/each}
      </div>
      {#if !shown.length}
        <p class="empty">{!items.length && loading?'Загрузка справочника…':!items.length?'Локальные данные отсутствуют.':missingSection?'В локальном каталоге нет раздела «'+labels.get(category)+'».':loading?'Пока нет совпадений. Каталог обновляется…':'По запросу ничего не найдено.'}</p>
      {/if}
    </section>
    <section tabindex="-1" aria-label="Подробности предмета" class="details" bind:this={details}>
      {#if item}
        <div class="detail-title">
          <div><small>{labels.get(item.category)}</small><h1>{title}</h1>{#if title!==item.name}<span>{item.name}</span>{/if}</div>
          {#if catalogImage(item.image)}{#key item.image}<img src={catalogImage(item.image)} alt="" onerror={e=>e.currentTarget.hidden=true}/>{/key}{/if}
        </div>
        {#if fields.length}
          <dl>{#each fields as [label,value]}<div><dt>{label}</dt><dd>{value}</dd></div>{/each}</dl>
        {:else if item.acquisition}<p>{item.acquisition}</p>{/if}
        {#if expanded && item.description}<p class="description">{item.description}</p>{/if}
        <nav aria-label="Сведения о предмете">
          {#if item.wiki}<a href={item.wiki} target="_blank" rel="noreferrer">Wiki</a>{/if}
          {#if item.guide_source}<a href={item.guide_source} target="_blank" rel="noreferrer">Способ добычи</a>{/if}
          {#if item.market}<a href={item.market} target="_blank" rel="noreferrer">WFM</a>{/if}
        </nav>
      {/if}
    </section>
  </div>
  <footer><span role="status">{status || '↑ ↓ Выбор　 Enter Подробности'}</span>{#if retry}<button onclick={load}>Повторить</button>{/if}</footer>
</main>

<style>
  :global(*){box-sizing:border-box}
  :global(html),:global(body),:global(#app){height:100%;margin:0}
  main{font:14px/1.35 "Segoe UI",sans-serif;color:#e3e7e5;background:radial-gradient(ellipse at 86% 6%,#263d41 0,transparent 58%),linear-gradient(130deg,#172831,#0c1720);height:100%;padding:16px 21px 12px;display:grid;grid-template-rows:auto auto minmax(0,1fr) auto;gap:12px;border:1px solid #ae8754}
  button,input,select{font:inherit;color:inherit}button{cursor:pointer}
  header,.toolbar,footer,.detail-title,.section-title{display:flex;align-items:center;justify-content:space-between;gap:12px}
  .brand{color:#d9b786;font:600 13px Georgia,serif;letter-spacing:.18em}
  .close,footer button{padding:1px 3px;border:0;background:transparent;color:#aec0c4;font-size:12px}
  kbd{font:11px "Segoe UI",sans-serif;border:1px solid #576969;border-radius:3px;padding:2px 6px;margin-left:4px}
  .search{display:flex;align-items:center;flex:1;min-width:0;background:#0b1821;border:1px solid #7f795e;border-radius:4px}
  .search:focus-within{border-color:#d6b171;box-shadow:0 0 0 1px #b58b4829}
  .search>span{font-size:25px;line-height:1;color:#c7a674;padding:0 12px}
  input{outline:none;border:0;background:none;width:100%;padding:10px 12px 10px 0;font-size:17px}
  input::placeholder{color:#94a4aa}select{border:1px solid #50636a;border-radius:4px;background:#152731;padding:10px;max-width:38%}
  button:focus-visible,select:focus-visible,a:focus-visible{outline:2px solid #efcd92;outline-offset:-2px}
  .columns{min-height:0;display:grid;grid-template-columns:minmax(155px,.8fr) minmax(0,1.35fr);border-block:1px solid #5b614f80}
  .matches,.details{min-height:0}.matches{display:flex;flex-direction:column;padding:12px 13px 10px 0;border-right:1px solid #69726665}
  .section-title,.detail-title small{font-size:10px;letter-spacing:.12em;text-transform:uppercase;color:#b9ac8c}
  .section-title{padding:0 8px 8px}.section-title span{letter-spacing:normal;color:#a6babf}
  #matches,.details{overflow:auto;scrollbar-width:thin;scrollbar-color:#506065 transparent}
  #matches button{display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%;padding:8px 9px;border:0;border-left:2px solid transparent;text-align:left;background:transparent;color:#cfdbdc}
  #matches button.current{background:#294047;border-color:#deb77b;color:#f5e0bb}#matches button:hover{background:#273c44}
  #matches strong{font-size:13px;font-weight:600;overflow-wrap:anywhere}#matches small{font-size:10px;color:#a3b7bd;text-align:right}
  .details{padding:14px 0 12px 19px;outline:none}.details:focus-visible .detail-title{border-bottom-color:#b9965a}
  .detail-title{padding-bottom:10px;border-bottom:1px solid #65716166;min-height:55px}
  .detail-title img{width:60px;height:53px;object-fit:contain}
  h1{margin:2px 0 0;font:500 27px/1.12 Georgia,serif;color:#f3ddb6;overflow-wrap:anywhere}
  .detail-title span,.description,.empty{color:#aabdc1}.detail-title span{font-size:12px}
  dl{margin:7px 0}dl div{display:grid;grid-template-columns:104px 1fr;gap:8px;padding:4px 0}dt{font-size:12px;color:#a4b7bc}dd{margin:0;overflow-wrap:anywhere}
  p{font-size:13px;line-height:1.55}.empty{padding:0 8px}
  nav{display:flex;gap:14px;flex-wrap:wrap;margin-top:12px}a,footer button{color:#ddbc88;font-size:12px}a{text-decoration:none}a:hover{text-decoration:underline}
  footer{min-height:18px;color:#a5b6b9;font-size:11px}
  @media(max-width:550px){main{padding:10px;gap:8px}.columns{grid-template-columns:34% 1fr}.matches{padding-right:5px}.details{padding-left:9px}#matches button{display:block}#matches small{display:block;text-align:left}dl div{grid-template-columns:80px 1fr}}
</style>
