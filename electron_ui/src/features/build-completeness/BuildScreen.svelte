<script module>
  // Keep the editor intact across workspace navigation, without writing unverified
  // drafts into the saved library used by Goals and reservations.
  let pending;
</script>

<script>
  import {untrack, onMount} from 'svelte';
  import {readExternal,bookmark} from './external.mjs';
  import {sourceType} from './source.mjs';
  import SavedBuilds from './SavedBuilds.svelte';
  import RankPicker from './RankPicker.svelte';
  import {baseCapacity,emptySetup,loadout} from './equipment.mjs';
  import EquipmentPassport from './EquipmentPassport.svelte';
  import {collectionName as name, searchCollection} from '../collection-crafting/labels.mjs';
  import {call} from '../planning-bridge.mjs';
  import {polarities, newSlot, newBuild, maxBytes, exportBuild, copyName, openLibrary,
          compatible, placement, libraryCards, swapMods, validate, evaluateDraft, loadSnapshot, farmTargets, reserveRows, indexIds, resolveBuildIds} from './model.mjs';
  import LibraryShelf from './LibraryShelf.svelte';
  import ModPreview from './ModPreview.svelte';
  import {previewController,previewTarget} from './mod-preview.mjs';
  import SlotGrid from './SlotGrid.svelte';
  import BuildStatistics from './BuildStatistics.svelte';

  let {inventoryRevision,onreserved,onfarm,initialBuild=''}=$props();
  const labels={ready:'Готово',upgrade:'Прокачать',missing:'Не хватает',unknown:'Нет данных о наличии',empty:'Свободно'};
  const format=n=>n==null?'Неизвестно':n.toLocaleString('ru-RU');
  const clock=()=>Date.now()/1000;
  let now=$state(clock()), revision=$state(0), serial=0;
  let snapshot=$state.raw({items:[]}), loading=$state(true), error=$state(''), message=$state('');
  let library=$state.raw(null), saved=$state.raw([]), current=$state(''), draft=$state(newBuild()), dirty=$state(false);
  let group=$state(0), position=$state(-1), mode=$state('equipment'), query=$state(''), limit=$state(40);
  let savedDialog=$state(), fileInput=$state();
  let more=$state(), shelf=$state(), input=$state(), transfer=$state(), review=$state(), preview=$state.raw(null), busy=$state(false);
  let importing=$state(false);
  let text=$state(''), importError=$state(''), exporting=$state(false), reviewError=$state('');
  let saving=$state(false), warning=$state('');
  const invalid=$derived(loading?'':report.invalid);
  const saveStatus=$derived(loading?'Загрузка…':saving?'Проверка…':!library?'Только чтение':dirty?'Не сохранён':invalid?'Исправить':current?'Сохранён':'Черновик');
  function closeActions(event) {
    if(more?.open && !more.contains(event.target))more.open=false;
  }
  function secondary(action) {
    more.open=false;
    more.querySelector('summary').focus();
    if(action==='copy')save(true);
    else jsonDialog(action==='export');
  }
  const catalog=$derived(new Map(snapshot.items.map(item=>[item.id,item])));
  const equipment=$derived(catalog.get(gear?.id));
  let replacing=$state(false);
  const mismatch=$derived(loading ? [] : (gear?.slots ?? []).flatMap((slot,i)=>
    slot.id && !compatible(equipment,catalog.get(slot.id),i) ? [i] : []));
  function detachMismatch() {
    if(!window.confirm('Снять несовместимые моды из черновика?'))return;
    for(const i of mismatch) Object.assign(gear.slots[i],{id:'',rank:0});
    gear.slots.length=Math.min(gear.slots.length,8+(equipment?.sockets?.length ?? 0));
    position=0;
    changed();
  }
  function allowed(row) {
    if (row?.kind!==mode) return false;
    if (mode==='equipment') return row.accepts?.length && !draft.equipment.some(g=>g.id===row.id);
    return placement(equipment,gear,row,catalog,position)>=0;
  }
  const cards=$derived(libraryCards(snapshot.items));
  const options=$derived(cards.filter(allowed)
    .sort((a,b)=>name(a).localeCompare(name(b),'ru')));
  const filtered=$derived(searchCollection(options,query));
  const report=$derived(evaluateDraft(draft,snapshot,now));
  const gear=$derived(draft.equipment[group]);
  const part=$derived(report.equipment[group]);
  const selected=$derived(gear?.slots[position]);
  const detail=$derived(part?.slots[position]);
  const selectedMod=$derived(catalog.get(selected?.id));
  const extraSlot=$derived(!!equipment?.sockets && position>=8+equipment.sockets.length);
  let inspection=$state.raw(null);
  const hovering=previewController(value=>inspection=value);
  const inspect=previewTarget(hovering);
  onMount(()=>{
    const dismiss=()=>hovering.clear();
    const escape=e=>{if(e.key==='Escape')dismiss();};
    window.addEventListener('keydown',escape,true);window.addEventListener('blur',dismiss);window.addEventListener('resize',dismiss);
    window.addEventListener('scroll',dismiss,true);window.addEventListener('dragstart',dismiss,true);
    return ()=>{dismiss();window.removeEventListener('keydown',escape,true);window.removeEventListener('blur',dismiss);window.removeEventListener('resize',dismiss);
      window.removeEventListener('scroll',dismiss,true);window.removeEventListener('dragstart',dismiss,true);};
  });
  const reserve=$derived(reserveRows(draft,report,snapshot.sales_keys,snapshot.equipped));
  const results=$derived(report.equipment.flatMap(row=>[row,...row.slots]).filter(row=>row.status!=='empty'));
  const unchecked=$derived(results.filter(row=>row.status==='unknown').length);
  const noStockData=$derived(unchecked>0 && unchecked===results.length);
  const ready=$derived(results.filter(row=>row.status==='ready').length);
  const readyGear=$derived(report.equipment.filter(row=>row.status==='ready').length);
  const stale=$derived(results.some(row=>row.stale));

  onMount(()=>{
    try {
      library=openLibrary(window.localStorage);
      saved=library.list();
      if (pending) {
        const previous=saved.find(r=>r.id===pending.current);
        replace(pending.build,previous && previous.updatedAt===pending.updatedAt ? previous.id : '');
        dirty=true;
        focusGear(pending.group);
        position=pending.position;
        pending=null;
        if(initialBuild && initialBuild!==current) {
          if(saved.some(r=>r.id===initialBuild))open(initialBuild); // existing discard confirmation protects the draft
          else message='Билд цели больше не сохранён. Несохранённый черновик оставлен открытым.';
        }
      } else if (initialBuild) {
        if(saved.some(r=>r.id===initialBuild))open(initialBuild);
        else message='Билд цели больше не сохранён. Другой билд не выбран.';
      } else if (saved.length) open(saved[0].id);
    } catch { message='Не удалось прочитать билды. Сохранение отключено, доступен экспорт JSON.'; }
    return ()=>{
      pending=dirty ? {current,group,position,build:$state.snapshot(draft),
        updatedAt:saved.find(row=>row.id===current)?.updatedAt} : null;
    };
  });
  // Stop counting a cached quote as soon as its freshness window ends.
  $effect(()=>{
    let next=Infinity;
    for(const gear of draft.equipment) {
      for(const row of [gear,...gear.slots]) {
        for(const price of catalog.get(row.id)?.prices ?? []) {
          const expiry=price.at+(snapshot.price_ttl ?? 1800);
          if(expiry>now)next=Math.min(next,expiry);
        }
      }
    }
    if(!Number.isFinite(next))return;
    const timer=setTimeout(()=>now=clock(),Math.max(1,(next-clock())*1000+5));
    return ()=>clearTimeout(timer);
  });
  $effect(()=>{
    void inventoryRevision; void revision;
    const token=++serial;
    untrack(()=>{
      loading=true; error=''; warning=''; preview=null;
      if (review?.open && !busy) review.close();
      call('build_catalog').then(result=>{
        if(token!==serial)return;
        if(result.missing?.length) warning='Часть метаданных WFCD недоступна. Показаны только подтверждённые варианты.';
        return loadSnapshot();
      }).then(value=>{
        if(token!==serial)return;
        snapshot=value;
        if(!warning && value.verified===false) warning=value.fingerprint ?
          'Остатки из сохранённого снимка. Текущее наличие не подтверждено.' : 'Инвентарь не синхронизирован. Наличие неизвестно.';
        resolveBuildIds(draft,indexIds(value.items));
        now=clock();
      }).catch(e=>{
        if(token!==serial)return;
        snapshot={items:[]}; error=e.message;
      }).finally(()=>{if(token===serial)loading=false;});
    });
    return ()=>{serial++};
  });

  function section(value) {
    replacing=false; mode=value; query=''; limit=40;
    shelf?.scrollTo(0,0);
  }
  function toggleReplacement() {
    const next=!replacing;
    section('equipment');
    replacing=next;
    input.focus();
  }
  function focusGear(i) {
    group=i;
    position=draft.equipment[i]?.slots.findIndex(slot=>slot.id) ?? -1;
    section(draft.equipment[i]?'mod':'equipment');
    if(position<0)position=0;
  }
  function replace(next,id='') {
    current=id; now=clock(); draft=resolveBuildIds(structuredClone(next),indexIds(snapshot.items)); dirty=!id && !!next.equipment.length;
    focusGear(0); message='';
  }
  function mayLeave() { return !dirty || window.confirm('Отбросить несохранённые изменения билда?'); }
  function open(id) {
    if(saving || !mayLeave())return false;
    replace(saved.find(row=>row.id===id)?.build ?? newBuild(),id);
    return true;
  }
  function rename(id,title) {
    library.rename(id,title);
    saved=library.list();
    if(current===id)draft.name=title;
  }
  function removeSaved(id) {
    library.remove(id);
    saved=library.list();
    if(current!==id)return;
    current=''; dirty=true;
  }
  function changed() {
    if(gear?.setup && equipment?.kind==='equipment')gear.capacity=baseCapacity(gear,equipment);
    dirty=true; message='';
  }
  function setup(key,value) {
    gear.setup={...(gear.setup ?? emptySetup()),[key]:value};
    changed();
  }
  function setPolarity(index,key,value) {
    ensureSlot(index);
    const slot=gear.slots[index];
    if(key==='original' && slot.polarity==null && value)slot.polarity=value;
    slot[key]=value;
    changed();
  }
  async function verified(next) {
    validate(next,catalog);
    const token=serial;
    const result=await call('build_validate',{build:loadout(next)});
    if (token!==serial || !result?.valid) throw new Error('Каталог изменился. Проверь билд заново.');
  }
  async function save(copy=false) {
    if(saving || loading)return false;
    saving=true;
    try {
      const next=$state.snapshot(draft), id=current;
      await verified(next);
      if(id!==current || JSON.stringify(next)!==JSON.stringify(draft))throw new Error('Билд изменился. Сохрани его заново.');
      if(copy)next.name=copyName(next.name,saved);
      current=library.save(copy?'':id,next,catalog);
      draft.name=next.name;
      saved=library.list(); dirty=false; message='';
      return true;
    } catch(e) {message=e.name==='Error'?e.message:'Сохранение недоступно. Экспортируй билд в JSON.'; return false;}
    finally {saving=false;}
  }
  function dropMod(event,i) {
    event.preventDefault();
    const source=event.dataTransfer.getData('application/x-tenno-slot');
    if(source!=='') {
      if(Number(source)===i)return;
      if(!swapMods(gear,catalog,Number(source),i)) {
        message='Мод не подходит к выбранному слоту.';
        return;
      }
      trimExtras();selectSlot(i);changed();
      return;
    }
    const id=event.dataTransfer.getData('application/x-tenno-mod');
    const item=catalog.get(id);
    if(item?.kind!=='mod')return;
    if(placement(equipment,gear,item,catalog,i,true)<0) {
      message=gear.slots[i]?.id?'Сначала освободи слот.':'Мод не подходит к выбранному слоту.';
      return;
    }
    add(item,Number(event.dataTransfer.getData('application/x-tenno-rank')),i);
  }
  function add(item,rank=0,target=null) {
    if(!allowed(item))return;
    if(item.kind==='equipment') {
      if(replacing && gear) {
        gear.id=item.id;
        gear.capacity=null;
        gear.setup=emptySetup();
        for(const slot of gear.slots)delete slot.original;
        while(gear.slots.length>8+item.sockets.length && !gear.slots.at(-1).id)gear.slots.pop();
        focusGear(group);
        changed();
        return;
      }
      if(draft.equipment.length>=16)return;
      draft.equipment.push({id:item.id,capacity:null,setup:emptySetup(),slots:[]});
      focusGear(draft.equipment.length-1);
    } else {
      if(!gear)return;
      const index=placement(equipment,gear,item,catalog,target ?? position,target!==null);
      if(index<0 || !Number.isInteger(rank) || rank<0 || rank>item.max_rank)return;
      position=index;
      ensureSlot();
      Object.assign(gear.slots[position],{id:item.id,rank});
    }
    now=clock(); changed();
  }
  // Empty cells are visual placeholders until the user assigns a mod or polarity.
  function ensureSlot(index=position) {
    while(gear.slots.length<=index)gear.slots.push(newSlot());
  }
  function selectSlot(index) {
    position=index;
    if(mode!=='mod')section('mod');
  }
  function trimExtras() {
    if(!equipment?.sockets)return;
    while(gear.slots.length>8+equipment.sockets.length && !gear.slots.at(-1).id)gear.slots.pop();
    if(position>=gear.slots.length)position=0;
  }
  function clearSlot() {
    Object.assign(selected,{id:'',rank:0});
    trimExtras();
    changed();
  }
  function jsonDialog(output) {
    try {
      exporting=output; importError=''; text=output ? exportBuild(draft) : '';
      if(fileInput)fileInput.value='';
      transfer.showModal();
    } catch(e){message=e.message;}
  }
  async function readFile(file) {
    if(!file)return;
    text='';
    if(file.size>maxBytes){importError='Файл больше 256 КБ.';return;}
    try {text=await file.text();importError='';} catch {importError='Файл недоступен.';}
  }
  function download() {
    const link=document.createElement('a');
    link.href=URL.createObjectURL(new Blob([text],{type:'application/json'}));
    link.download=(draft.name.replace(/[<>:"/\\|?*]/g,'_').trim() || 'Tenno Trade')+'.json';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  }
  async function paste() {
    try {
      text=await navigator.clipboard.readText();
      importError='';
      if(fileInput)fileInput.value='';
    } catch {importError='Вставь JSON в поле сочетанием Ctrl+V.';}
  }
  async function accept() {
    if(importing)return;
    try {
      importing=true;
      const inputText=text, revision=serial;
      const next=await readExternal(inputText,catalog,slug=>window.tenno.arsenyxBuild(slug));
      if(!transfer.open || inputText!==text || revision!==serial)return;
      const problem=evaluateDraft(next,snapshot,clock()).invalid;
      if(!problem)await verified(next);
      if(!transfer.open || inputText!==text)return;
      if(!mayLeave())return;
      replace(next); transfer.close();
      if(problem){
        const index=report.equipment.findIndex((g,i)=>!catalog.has(draft.equipment[i].id) || g.slots.some(s=>s.invalidReason));
        if(index!==-1) {
          focusGear(index);
          position=Math.max(0,part.slots.findIndex(s=>s.invalidReason));
        }
      } else message='Открыт новый черновик. Сохрани его в библиотеке.';
    } catch(e){importError=e.message;}
    finally {importing=false;}
  }
  async function farm() {
    if(loading || invalid || !report.missing.length || (dirty && !await save()))return;
    try {
      const key='tenno.farm.targets.v1';
      const previous=JSON.parse(window.localStorage.getItem(key) ?? '[]');
      if(!Array.isArray(previous) || !previous.every(x=>typeof x?.id==='string' && x.id &&
        Number.isSafeInteger(x.quantity) && x.quantity>0 && x.quantity<=999999999)) throw new Error();
      const goals=farmTargets(previous,report.missing,catalog);
      window.localStorage.setItem(key,JSON.stringify(goals));
      onfarm(report.missing[0].id);
    } catch {message='Не удалось обновить цели фарма. Проверь локальное хранилище.';}
  }
  async function check() {
    if(busy || loading || invalid || !reserve.length)return;
    const token=serial;
    busy=true; reviewError=''; preview=null; review.showModal();
    try {
      const next=$state.snapshot(draft);
      await verified(next);
      const offer=await call('craft_reserve_preview',{fingerprint:snapshot.fingerprint,build:reserve,loadout:loadout(next)});
      if(!review.open)return;
      if(token!==serial)throw new Error('Снимок обновлён. Проверь резерв заново.');
      if(offer.rows.length)preview=offer;
      else reviewError='Эти копии уже в резерве.';
    } catch(e){reviewError=e.message;}
    finally {busy=false;}
  }
  async function confirmReservation() {
    if(!preview || busy || !review.open)return;
    busy=true;
    try {
      await call('craft_reserve_confirm',{ticket:preview.ticket,confirmed:true});
      review.close(); onreserved();
    } catch(e){reviewError=e.message;}
    finally {preview=null;busy=false;}
  }
</script>

<svelte:window onpointerdown={closeActions} onfocusin={closeActions}
  onkeydown={e=>{if(e.key==='Escape' && more?.open){more.open=false;more.querySelector('summary').focus();}}}/>

{#if inspection}<ModPreview preview={inspection} {now} ttl={snapshot.price_ttl ?? 1800}/>{/if}
<SavedBuilds bind:this={savedDialog} {saved} {current} {dirty} {catalog} onopen={open} onrename={rename} ondelete={removeSaved}/>
<section class="builds" aria-label="Мои билды">
  <header>
    <h2 class="heading">
      <svg viewBox="0 0 32 32" aria-hidden="true">
        <path d="M16 1 28 14 16 31 4 14Z M8 11 16 6 24 11 16 25Z M1 9l2 11 9 7 M31 9l-2 11-9 7"/>
        <path d="m16 10 3 5-3 6-3-6Z" fill="currentColor"/>
      </svg>
      Мои билды
    </h2>
    <div class="build-title">
      <input aria-label="Название билда" placeholder="Название билда" maxlength="80"
        bind:value={draft.name} oninput={changed} aria-describedby="full-build-name"/>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 16 12-12 4 4L8 20l-5 1Z M13 7l4 4"/></svg>
      <span id="full-build-name" role="tooltip">{draft.name}</span>
    </div>
    <span class="save-state" class:saved={library && current && !dirty && !invalid && !loading} aria-live="polite">
      <svg viewBox="0 0 20 20" aria-hidden="true">
        <path d="M10 1 17 4v7l-2 4-5 4-5-4-2-4V4Z" fill="currentColor" fill-opacity=".12"/>
        {#if library && current && !dirty && !invalid && !loading}<path d="m6 10 3 3 5-6"/>
        {:else}<path d="M10 6v5m0 3v.1"/>{/if}
      </svg>
      {saveStatus}
    </span>
    <div class="file-tools" role="group" aria-label="Действия с билдами">
      <div class="build-files">
        <button onclick={()=>open('')}><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 2h10l4 4v12H3ZM12 2v5h5M10 8v7m-3.5-3.5h7"/></svg>Новый</button>
        <button class="open-build" disabled={!library || saving} onclick={()=>savedDialog.show()}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 19V4h7l3 3h8v4 M2 19l4-8h16l-4 8Z M8 14h5"/></svg>
          Библиотека
        </button>
      <button class="open-build" aria-label="Импорт билда" disabled={loading} onclick={()=>jsonDialog(false)}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v11m-4-4 4 4 4-4M4 15v5h16v-5"/></svg>
        Импорт
      </button>
      </div>
      <details bind:this={more}>
        <summary aria-label="Другие действия" title="Копия и экспорт">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12h.1M12 12h.1M20 12h.1" stroke-width="4"/></svg>
        </summary>
        <div class="action-list">
          {#if current}<button disabled={!library || saving || loading || !!invalid} onclick={()=>secondary('copy')}>Сохранить копию</button>{/if}
          <button onclick={()=>secondary('export')}>Экспорт JSON</button>
        </div>
      </details>
    </div>
    <button class="gold save" disabled={!library || saving || loading || !gear || !!invalid} onclick={()=>save()}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 3h13l4 4v14H3V3Z M7 3v6h9V3 M7 21v-8h10v8"/></svg>
      Сохранить
    </button>
  </header>
  {#if error || message || warning || stale || invalid}
    <div role="status">{#if error}{error}{:else if gear && !loading && equipment?.kind!=='equipment'}
      Замени снаряжение · {gear.id.split('/').at(-1)}
    {:else if mismatch.length}
      Исправь слоты {mismatch.map(i=>i+1).join(', ')} · {detail?.invalidReason || invalid}
      <button onclick={detachMismatch}>Снять несовместимые</button>
    {:else}{message || invalid || warning} {stale?'Есть устаревшие цены WFM. Общая стоимость неизвестна.':''}{/if}</div>
  {/if}
  <div class="columns">
    <LibraryShelf {inspect} {replacing} onswap={toggleReplacement} {mode} {gear} {part} {selected} {draft} {loading} {options} {filtered}
      bind:query bind:limit bind:input bind:shelf onmode={section} onadd={add} onrefresh={()=>revision++}/>

    <section class="layout" aria-label="Снаряжение и слоты">
      {#if gear}
        <EquipmentPassport {gear} {part} {catalog} {group} {labels} equipment={draft.equipment}
          onselect={focusGear} onadd={()=>{section('equipment');input.focus();}}
          onremove={()=>{draft.equipment.splice(group,1);focusGear(Math.max(0,group-1));changed();}}
          onsetup={setup} onpolarity={setPolarity}/>
        <SlotGrid {inspect} {mismatch} onmoddrop={dropMod} {gear} {part} {catalog} {position} {labels} onselect={selectSlot}/>
        <div class="edit-row" role="group" aria-label="Управление выбранным слотом">
          <span class="number">
            <span class="slot-map" aria-hidden="true">
              {#each Array(8) as _,i}<i class:lit={i===position%8}></i>{/each}
            </span>
            Слот <b>{String(position+1).padStart(2,'0')}</b>
          </span>
          <label class="choose-rank">Ранг
            <RankPicker label={'Ранг · слот '+(position+1)} value={selected?.id?selected.rank:null}
              max={selectedMod?.max_rank} onchange={r=>{selected.rank=r;changed();}}/>
          </label>
          <label>Полярность
            <select aria-label={'Полярность · слот '+(position+1)} value={selected?.polarity ?? ''}
              onchange={e=>setPolarity(position,'polarity',e.currentTarget.value || null)}>
              <option value="">Неизвестна</option>
              {#each Object.entries(polarities) as [id,title]}<option value={id}>{title}</option>{/each}
            </select>
          </label>
          <button disabled={!selected?.id && !extraSlot} aria-label={'Снять мод · слот '+(position+1)} title="Освободить слот, сохранив полярность" class="detach" onclick={clearSlot}>
            <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 13v3h12v-3M10 12V3m-4 4 4-4 4 4"/></svg>
            Снять
          </button>
        </div>
      {:else}
        <div class="empty"><span>◇</span><h2>С чего начнём?</h2><p>Выбери варфрейм, оружие или компаньона слева.<br/>Затем добавь моды и задай нужные ранги.</p></div>
      {/if}
    </section>

    <aside>
      <BuildStatistics shards={draft.source?.shards} equipment={draft.equipment} {catalog} {group}/>
      {#if draft.source}
        <details class="summary origin"><summary>{sourceType(draft.source.url)} · источник и дополнения</summary>
          <input readonly value={draft.source.url} aria-label="Исходная ссылка" onfocus={e=>e.currentTarget.select()}/>
          <p>Неуказанные ранги и полярности требуют проверки. {#if draft.source.shards?.id===gear?.id}Учтены багровые осколки на силу и длительность. {/if}Остальные дополнения ниже сохранены для справки и не участвуют в расчёте.</p>
          {#each draft.source.notes as note}<p>{note}</p>{/each}
        </details>
      {/if}
      <details class="summary"><summary>Комплектность и затраты <span>{loading || invalid || noStockData?'—':ready+'/'+results.length}</span></summary>
        <div class="completion" title="Учитываются снаряжение в наличии и моды нужного ранга. Пустые слоты не входят в расчёт.">
          {#if loading || invalid}
            <h2>Комплектность <span role="status">{loading?'Проверка…':'Не проверен'}</span></h2>
          {:else if noStockData}
            <h2>Комплектность <span role="status">Нет данных о наличии</span></h2>
          {:else}
            <h2>Комплектность <b>{ready} / {results.length}</b></h2>
            <div class="gauge" style:--units={results.length<=16?results.length || 1:1}>
              <progress value={ready} max={results.length || 1} aria-label="Готовые предметы"></progress>
            </div>
            <div class="counts" aria-live="polite">
              <span>Снаряжение <b>{readyGear}/{report.equipment.length}</b></span>
              <span>Моды <b>{ready-readyGear}/{results.length-report.equipment.length}</b></span>
              {#if unchecked}<span>Нет данных · {unchecked}</span>{/if}
            </div>
          {/if}
        </div>
        {#if !noStockData}
          <dl class="totals" aria-label="Затраты на весь билд">
            {#each [['Платина',report.platinum],['Эндо',report.endo],['Кредиты',report.credits]] as [label,value]}
              <div>
                <dt>{label}</dt>
                <dd title={!loading&&!invalid&&results.length?format(value):''}>{!loading&&!invalid&&results.length?(value==null?'?':format(value)):'—'}</dd>
              </div>
            {/each}
          </dl>
        {/if}
      </details>
      <button class="gold farm-action" disabled={loading || saving || !!invalid || !report.missing.length || (dirty && !library)} onclick={farm}>
        <span>{dirty ? 'Сохранить билд и добавить в план фарма' : 'Добавить в план фарма'}</span>
        {#if !loading && !invalid && report.missing.length}
          <small>Все позиции с подтверждённым дефицитом: {report.missing.length}</small>
        {/if}
      </button>
      <button disabled={busy || loading || !!invalid || !reserve.length} onclick={check}>Проверить резерв{!loading&&!invalid&&!unchecked?' · '+reserve.length:''}</button>
    </aside>
  </div>

  <dialog bind:this={transfer} aria-label={exporting ? 'Экспорт билда' : 'Импорт билда'}>
    <h2>{exporting?'Экспорт · Tenno Trade JSON':'Импорт билда'}</h2>
    {#if !exporting}
      <p>Вставь ссылку Arsenyx (/builds/…), Alan.Games (/builder/#b=…) или JSON Tenno Trade v1–3. Откроется черновик. Неизвестные параметры проверь вручную.</p>
      <details><summary>Overframe · локальная закладка</summary>
        <p>Скопируй код в адрес новой закладки. Открой публичный билд, дождись появления кнопки Copy и нажми закладку. Она копирует видимую ссылку Copy, название и число форм. Ничего не отправляется.</p>
        <button onclick={async()=>{try{await navigator.clipboard.writeText(bookmark); importError='Код закладки скопирован.';}catch{importError='Буфер недоступен.';}}}>Скопировать закладку</button>
        <p>Вставь результат целиком: ячейки, пропуски, ранги и полярности читаются локально. Если ссылки Copy нет, можно вручную вставить адрес первой строкой и перечислить моды с точными ячейками. Например, 1 | Serration | 10 | madurai. Для спецслотов замени номер на aura, stance или exilus. Прочие строки сохраняются как заметки.</p>
        <p>Дополнительные строки по образцу item | Soma, forma | 6, rank | 30, boost | 1 (0 без усиления).</p>
      </details>
      <button type="button" onclick={()=>{fileInput.value='';fileInput.click();}}>Выбрать файл JSON</button>
      <input hidden style="display:none" bind:this={fileInput} type="file" accept=".json,application/json" onchange={e=>readFile(e.currentTarget.files[0])}/>
    {:else}<p>Скачай файл или скопируй JSON. Остатки и цены в него не входят.</p>{/if}
    <textarea aria-label="JSON билда" placeholder={exporting?'':'Ссылка на билд, текст из закладки или JSON'} bind:value={text} readonly={exporting} onfocus={e=>{if(exporting)e.currentTarget.select();}}></textarea>
    {#if importError}<p role="alert">{importError}</p>{/if}
    <div class="actions">
      <button onclick={()=>transfer.close()}>Закрыть</button>
      {#if exporting}
        <button onclick={download}>Скачать файл</button>
        <button class="gold" onclick={async()=>{try{await navigator.clipboard.writeText(text);transfer.close();message='JSON скопирован.';}catch{importError='Выдели текст и скопируй его вручную.';}}}>Скопировать JSON</button>
      {:else}<button onclick={paste}>Вставить из буфера</button><button class="gold" onclick={accept} disabled={importing}>{importing?'Читаю…':'Открыть черновик'}</button>{/if}
    </div>
  </dialog>
  <dialog bind:this={review} aria-label="Проверка резерва" onclose={()=>preview=null} oncancel={e=>{if(busy && preview)e.preventDefault();}}>
    <h2>Резерв для билда</h2>
    <p>В планировщике продаж увеличится резерв «Крафт» для свободных копий указанных рангов. Уже защищённые копии и ордера сохранятся.</p>
    {#if reviewError}<p role="alert">{reviewError}</p>{:else if !preview}<p>Проверяю остатки…</p>
    {:else}
      {#each preview.rows as row}
        <div class="change">{name(catalog.get(row.id))}{row.rank!=null?' · ранг '+row.rank:''} <b>{row.before} → {row.after}</b></div>
      {/each}
    {/if}
    <div class="actions">
      <button disabled={busy && !!preview} onclick={()=>review.close()}>Отмена</button>
      <button disabled={!preview || busy} class="gold" onclick={confirmReservation}>Подтвердить резерв</button>
    </div>
  </dialog>
</section>

<style>
  .origin{overflow-wrap:anywhere;font-size:12px}
  .origin input{width:100%;margin-block:5px}
  .origin p{margin:5px 0;color:var(--tt-muted,#b1c8c0)}
  .builds {--paper:#ece4d0;--gold:#e1c38a;--jade:#90deca;--rim:#a78c5554;--dim:#a6bcba;
    display:flex;flex-direction:column;gap:10px;height:calc(100vh - var(--tt-mast,70px) - 87px);
    min-height:448px;color:var(--paper);font:13px/1.4 Manrope,"Segoe UI",sans-serif}
  .builds :is(button,input,select,textarea) {font:inherit;color:var(--paper);background:#091c20ba;border:1px solid var(--rim);
    border-radius:3px;box-shadow:none;padding:7px 10px;min-height:32px;min-width:0;max-width:100%;text-transform:none;letter-spacing:normal}
  .builds button {cursor:pointer;transition:background .16s,border-color .16s}
  .builds button:hover:not(:disabled) {color:var(--gold);background:#a18a5030;border-color:#c3a665a1}
  .builds button:disabled {opacity:.46;cursor:default}
  .builds button.gold {background:linear-gradient(115deg,#ddc28f,#be975d);color:#132126;font-weight:800}
  .builds button.gold:hover:not(:disabled) {background:#ecd3a0;color:#101c1f}
  .builds :focus-visible {outline:2px solid var(--jade);outline-offset:-2px}
  .builds option {background:#0b2025;color:var(--paper)}
  header,.actions,.change {display:flex;align-items:center;gap:7px}
  .build-title {position:relative;min-width:0;flex:1}
  .builds header {gap:clamp(10px,1.3vw,23px);flex:none;height:36px}
  .builds header svg {width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.55;stroke-linecap:round;stroke-linejoin:round;flex:none}
  .builds header .heading {display:flex;align-items:center;gap:10px;white-space:nowrap;color:#f0d7a1;
    font:normal clamp(21px,1.8vw,27px)/1.15 Georgia,serif;text-shadow:0 2px 6px #000b}
  .builds header .heading svg {width:29px;height:31px;color:#dcbb79;stroke-width:1.35}
  .build-title {display:flex;align-items:center;border-left:1px solid #a48d5d69;padding-left:14px}
  .builds header .build-title input {width:100%;font-size:15px;font-weight:600;padding:4px 23px 4px 3px;
    background:transparent;border:0;border-bottom:1px solid #b1a07658;border-radius:0;text-overflow:ellipsis}
  .builds header .build-title input:focus {border-bottom-color:var(--jade);outline:0;text-overflow:clip}
  .builds header .build-title svg {position:absolute;right:3px;width:14px;color:#cab790;pointer-events:none}
  .save-state,.open-build,.file-tools,.file-tools button,.file-tools summary,.save {display:flex;align-items:center;gap:6px;white-space:nowrap}
  .save-state {color:var(--gold);font-size:12px}
  .save-state.saved {padding:4px 9px 4px 6px;border-radius:9px 2px;color:#a0efd1;border:1px solid #589881;
    background:linear-gradient(120deg,#205243,#102d28);box-shadow:inset 0 1px #c5ffdc30,0 1px 3px #010908;font-weight:600}
  .builds header .saved svg {width:18px;height:18px;filter:drop-shadow(0 0 3px #80f4bf66)}
  .build-files {display:flex;align-items:center;border:1px solid #977c4e;border-radius:3px 8px;
    background:linear-gradient(#31403a,#122024 65%);box-shadow:inset 0 1px #ffdfa333,inset 0 -2px #03090988,0 2px 3px #0005}
  .builds header .build-files svg {width:18px;height:18px;filter:drop-shadow(0 1px 0 #020909)}
  .build-files .open-build::before {content:"";position:absolute;left:0;top:5px;bottom:5px;width:1px;
    background:linear-gradient(transparent,#d1ad6b,transparent);box-shadow:1px 0 #030b0b88}
  .file-tools {gap:7px;color:var(--paper)}
  .builds .file-tools button,.open-build,.file-tools summary {background:transparent;cursor:pointer;border:none;
    padding:4px 7px;color:var(--paper);font:600 13px Manrope,"Segoe UI",sans-serif;min-height:32px}
  .file-tools summary {list-style:none;border-radius:3px}
  .file-tools summary::-webkit-details-marker {display:none}
  .builds .file-tools svg {color:var(--gold)}
  .builds .file-tools button:hover:not(:disabled),.open-build:not(.inactive):hover,.file-tools summary:hover,
  .file-tools details[open] summary {color:var(--gold);background:#baa06a22}
  .builds .open-build {position:relative}
  .open-build:focus-within {outline:2px solid var(--jade)}
  .file-tools details {position:relative}
  .file-tools .action-list {position:absolute;z-index:8;top:calc(100% + 5px);right:0;
    padding:5px;border:1px solid #997a4a;background:linear-gradient(130deg,#1d3637,#0b191b);box-shadow:0 12px 24px #0009}
  .builds .action-list button {width:100%;padding:8px 14px}
  .builds header .save {justify-content:center;gap:8px;padding:8px 19px;
    background:linear-gradient(110deg,#c59a5e,#f0d8a2 46%,#d1ac6d);
    box-shadow:inset 0 1px #fff3ccad,inset 0 -2px #754f2a88;clip-path:polygon(7px 0,100% 0,100% calc(100% - 7px),calc(100% - 7px) 100%,0 100%,0 7px)}
  .builds header .save svg {stroke-width:1.9}
  @media(max-width:1180px){
    .builds header .heading {gap:6px}
    .builds header .heading svg {width:24px}
    .builds header .build-title input {font-size:13px}
    .build-title {padding-left:8px}
    .file-tools {gap:2px}
    .builds .file-tools button,.open-build,.file-tools summary {padding:4px 6px;gap:4px}
    .builds header .save {padding:8px 14px}
  }
  .build-title [role=tooltip] {display:none;position:absolute;inset:calc(100% + 4px) 0 auto;z-index:5;
    padding:8px 12px;border:1px solid #af9967;background:#112629;box-shadow:0 6px 16px #0009;
    color:var(--paper);overflow-wrap:anywhere;pointer-events:none}
  .build-title:is(:hover,:focus-within) [role=tooltip]:not(:empty) {display:block}
  header button {white-space:nowrap}
  .columns {display:grid;grid-template-rows:minmax(0,1fr);grid-template-columns: minmax(200px,24fr) minmax(408px,53fr) minmax(202px,23fr);gap:12px;flex:1;min-height:0}
  .columns>section,.columns>aside {min-height:0;min-width:0;display:flex;flex-direction:column;gap:9px;padding:12px;
    background:linear-gradient(145deg,#142c30ed,#081517df);border:1px solid var(--rim);border-top-color:#bd9c5d;position:relative}
  .columns>section.layout {container-type:inline-size;background:linear-gradient(165deg,#0a1a1fdb,#061015aa 62%,#12282bcc)}
  .builds .farm-action {display:grid;justify-items:center;gap:3px;white-space:normal;line-height:1.2}
  .farm-action small {font-size:11px;line-height:1.25;color:#25332c;font-weight:600}
  .columns>aside {background:linear-gradient(175deg,#213936d9,#081717ed)}
  .summary {overflow:auto;min-height:0;max-height:35%;flex:none;scrollbar-width:thin;scrollbar-color:#ad925a66 transparent;overscroll-behavior:contain}
  .builds b {color:var(--gold)}
  .builds label,.builds p {font-size:12px;color:var(--dim);font-weight:500;line-height:1.55}
  [role=status] {color:var(--gold)}
  .builds [role=alert] {color:#f5a589}
  .builds h2 {margin:0;color:var(--paper);font:600 16px/1.35 Manrope,"Segoe UI",sans-serif;overflow-wrap:anywhere}
  .edit-row {
    flex:0 0 42px;box-sizing:border-box;display:flex;align-items:center;gap:10px;
    margin-inline:-4px;padding:3px 8px;white-space:nowrap;font-size:12px;
    background:linear-gradient(108deg,#35756357,transparent 28%),linear-gradient(#1b3031,#0c1c20 78%,#112327);
    border:1px solid #86724d;border-radius:4px;
    box-shadow:inset 0 1px #e6ce952b,inset 0 -2px #030a0c,inset 0 0 0 3px #0a161a,0 2px 4px #0006;
  }
  .number,.builds .edit-row button {display:flex;align-items:center;justify-content:center;gap:6px;flex:none}
  .number {padding:0 7px;color:var(--paper);font-weight:600}
  .number b {color:var(--jade);font-size:16px;font-variant-numeric:tabular-nums}
  .slot-map {display:grid;grid-template-columns:repeat(4,5px);gap:2px;margin-right:3px}
  .slot-map i {height:7px;border-radius:1px;background:#081718;box-shadow:inset 0 0 0 1px #a18d60}
  .slot-map .lit {background:#9df2d2;box-shadow:0 0 5px #74edc5}
  .edit-row label {
    position:relative;display:flex;align-items:center;gap:9px;min-width:0;flex:1;
    padding-left:12px;border-left:1px solid #a68f5869;line-height:1.15;cursor:pointer
  }
  .edit-row label:first-of-type {flex:0 1 112px}
  .edit-row label:not(.choose-rank)::after {
    content:"";position:absolute;right:10px;top:calc(50% - 5px);pointer-events:none;
    width:6px;height:6px;border:solid var(--gold);border-width:0 1.5px 1.5px 0;transform:rotate(45deg)
  }
  .builds .edit-row select {
    flex:1;width:0;min-height:28px;padding:2px 22px 2px 9px;appearance:none;cursor:pointer;
    color:var(--paper);font-size:13px;font-weight:600;background:linear-gradient(#071215,#112527);
    border:1px solid #8a795568;border-radius:3px;box-shadow:inset 0 2px 3px #0009,0 1px #d2bf8529
  }
  .builds .edit-row select:hover:enabled {border-color:var(--jade)}
  .edit-row select:disabled {opacity:.5;cursor:default}
  .builds .edit-row button {padding:3px 9px;min-height:28px;font-size:12px;font-weight:600;color:var(--gold);
    border-color:#a48753aa;border-radius:2px 7px;background:linear-gradient(#ad91542e,#4f452810);box-shadow:inset 0 1px #ffe3b426,0 1px 2px #0008}
  .detach svg {width:16px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
  @container (max-width:560px) {
    .edit-row {flex-basis:51.4px;gap:7px;padding-inline:7px}
    .number {gap:4px;padding:0 3px}
    .edit-row label {flex-direction:column;align-items:start;gap:1px;padding-left:9px;font-size:11px;flex:2}
    .edit-row label:first-of-type {flex:1}
    .edit-row label:not(.choose-rank)::after {right:7px;top:auto;bottom:11px}
    .builds .edit-row select {width:100%;flex:none;min-height:23px;padding:1px 17px 1px 5px;font-size:12px}
    .builds .edit-row button {padding:3px 6px;gap:3px}
  }
  @container (max-width:410px) {
    .slot-map,.detach svg {display:none}
    .edit-row {gap:4px}
    .edit-row label {padding-left:4px}
  }
  .empty {margin:auto;text-align:center;padding:25px}
  .empty>span {font:54px Georgia;color:var(--gold)}
  .summary>summary {cursor:pointer;color:var(--gold);font:600 12px/1.4 "Segoe UI",sans-serif;padding:4px 2px;border-bottom:1px solid var(--rim)}
  .summary>summary span {float:right;color:var(--jade)}
  .summary:open>summary {margin-bottom:5px}
  .summary>* {flex-shrink:0}
  .summary h2 {display:flex;justify-content:space-between;gap:4px}
  .builds .completion h2 {flex-wrap:wrap;font-size:14px;line-height:1.15}
  .completion h2 b,.counts b {color:var(--jade);font-variant-numeric:tabular-nums}
  .gauge {position:relative;margin:5px 0;padding:1px;border-radius:2px;background:#040d10;
    box-shadow:0 1px #c9b17465,0 -1px #030709,inset 0 0 0 1px #112122}
  .gauge progress {display:block;appearance:none;border:0;width:100%;height:6px;background:#0a1a1b}
  .gauge progress::-webkit-progress-bar {background:#0a1a1b}
  .gauge progress::-webkit-progress-value {background:linear-gradient(#a7f1cf,#5bbfa1 46%,#317f72);box-shadow:0 0 6px #65e9c55c}
  .gauge::after {content:"";position:absolute;inset:1px;pointer-events:none;
    background:linear-gradient(90deg,transparent calc(100% - 1px),#041517dc 0) 0 0 / calc(100% / var(--units)) 100%}
  .counts {display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 5px;color:var(--dim);font-size:12px}
  .counts b {margin-left:2px}
  @media(max-width:1180px),(max-height:750px) {
    .counts {font-size:11px;line-height:1.25}
    .gauge {margin:3px 0}
    .gauge progress {height:5px}
  }
  dl {margin:0;font-variant-numeric:tabular-nums}
  dt {color:var(--dim)} dd {margin:0;text-align:right;font-weight:600}
  .totals {display:flex;justify-content:space-between;margin:5px 0 7px;font-size:12px}
  .totals div:nth-child(2) {text-align:center}
  .totals div:last-child {text-align:right}
  .totals dd {font-size:13px;font-weight:700;color:var(--gold);text-align:inherit}
  @media(max-width:1180px),(max-height:750px) {
    .summary {gap:3px}
    .totals {margin:1px 0 2px;font-size:11px}
    .totals dd {font-size:12px}
    .builds header {gap:10px}
  }
  .builds dialog {margin:auto;width:min(570px,90vw);max-height:80vh;overflow:auto;padding:21px;
    border:1px solid #bea36a;background:linear-gradient(155deg,#193537,#09161c);color:var(--paper)}
  dialog::backdrop {background:#000a}
  dialog textarea {width:100%;height:235px;resize:vertical;margin-top:10px;font:13px monospace}
  .change {justify-content:space-between;padding:8px;border-block-end:1px solid var(--rim)}
  .actions {justify-content:flex-end;flex-wrap:wrap;margin-top:16px}
  :global(.workspace:has(.builds)>footer) {display:none}
  @media(max-width:1180px) {
    .columns {gap:7px;grid-template-columns:minmax(190px,24fr) minmax(378px,52fr) minmax(188px,24fr)}
    .columns>section,.columns>aside {padding:8px}
    .builds button {padding:6px}
  }
  @media(max-width:870px) {
    .builds header {flex-wrap:wrap;height:auto}.columns {grid-template-columns:200px minmax(368px,1fr)}
    .columns>aside {grid-column:1/-1;min-height:380px;max-height:65vh}.builds {height:auto}.layout {min-height:460px!important}
  }
</style>
