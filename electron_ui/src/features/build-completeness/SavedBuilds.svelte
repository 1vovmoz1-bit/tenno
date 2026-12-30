<script>
  import {flushSync} from 'svelte';
  import {catalogImage} from '../../catalog-search.mjs';
  import {collectionName, searchCollection} from '../collection-crafting/labels.mjs';
  import {indexIds, resolveId} from './model.mjs';

  let {saved, current, dirty, catalog, onopen, onrename, ondelete}=$props();
  let library, search, list, prompt, field=$state();
  let visible=$state(false), query=$state(''), filter=$state('');
  let target=$state.raw(null), deleting=$state(false), title=$state(''), error=$state('');
  const date=new Intl.DateTimeFormat('ru-RU',{dateStyle:'short',timeStyle:'short'});
  const ids=$derived(indexIds(catalog.values()));
  const rows=$derived(visible ? saved.map(row=>{
    const gear=row.build.equipment.map(item=>resolveId(item.id,ids));
    const items=gear.map(id=>catalog.get(id));
    return {...row,gear,items,description:items.map(item=>collectionName(item)).join(' · ')};
  }) : []);
  const choices=$derived(Array.from(new Set(rows.flatMap(row=>row.gear)), id=>({
    id,name:collectionName(catalog.get(id))
  })).sort((a,b)=>a.name.localeCompare(b.name,'ru')));
  const matches=$derived(rows.filter(row=>
    (!filter || row.gear.includes(filter)) &&
    (!query || searchCollection([{name:row.build.name},...row.items.filter(Boolean)],query).length)));

  function reset() {
    query=''; filter='';
    list.scrollTop=0;
    search.focus();
  }
  export function show() {
    flushSync(()=>{visible=true;query='';filter='';});
    library.showModal();
    list.scrollTop=0;
    search.focus();
  }
  function edit(row,remove=false) {
    flushSync(()=>{
      target=row;
      deleting=remove;
      title=row.build.name;
      error='';
    });
    prompt.showModal();
    if(!remove)field.select();
  }
  function apply(event) {
    event.preventDefault();
    try {
      if(deleting)ondelete(target.id);
      else onrename(target.id,title.trim());
    } catch (e) {
      error=e.message;
      return;
    }
    prompt.close();
    if(filter && !choices.some(option=>option.id===filter))filter='';
    if(!deleting)list.scrollTop=0;
    search.focus();
  }
</script>

<!-- svelte-ignore a11y_no_redundant_roles (workspace-wheel.mjs checks the explicit role before routing wheel events) -->
<dialog class="library" role="dialog" aria-label="Сохранённые билды" bind:this={library} onclose={()=>visible=false}>
  <div class="heading">
    <h2>Сохранённые билды</h2>
    <span aria-live="polite">{matches.length} из {saved.length}</span>
    <button class="icon" aria-label="Закрыть библиотеку" title="Закрыть" onclick={()=>library.close()}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5l14 14M5 19 19 5"/></svg>
    </button>
  </div>
  <div class="filters">
    <label>
      <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6.5"/><path d="m15 15 6 6"/></svg>
      <input type="search" bind:this={search} bind:value={query} oninput={()=>list.scrollTop=0}
        aria-label="Поиск по названию или снаряжению" placeholder="Название или снаряжение · RU / EN"/>
    </label>
    <select aria-label="Фильтр по снаряжению" bind:value={filter} onchange={()=>list.scrollTop=0}>
      <option value="">Всё снаряжение</option>
      {#each choices as item (item.id)}
        <option value={item.id}>{item.name}</option>
      {/each}
    </select>
  </div>
  <div class="entries" bind:this={list}>
    {#each matches as row (row.id)}
      {@const active=row.id===current}
      {@const image=catalogImage(row.items[0]?.image)}
      <div class="entry" class:active>
        <div class="seal" aria-hidden="true">
          {#key image}
            {#if image}<img src={image} alt="" loading="lazy" onerror={e=>e.currentTarget.hidden=true}/>{/if}
            <span>◇</span>
          {/key}
        </div>
        <div class="identity">
          <strong>{row.build.name}</strong>
          <div class="gear" title={row.description}>{row.description}</div>
          <div class="meta">
            {#if active}<b class:dirty>{dirty?'Текущий · Есть несохранённые правки':'Текущий'}</b>{/if}
            {row.updatedAt!=null?'Изменён '+date.format(row.updatedAt):'Дата изменения неизвестна'}
          </div>
        </div>
        <div class="actions">
          <button class="open" onclick={()=>{if(active || onopen(row.id))library.close();}}>
            {active?'Вернуться':'Открыть'}
          </button>
          <button class="icon" title="Переименовать" aria-label={'Переименовать «'+row.build.name+'»'} onclick={()=>edit(row)}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 16 12-12a2.8 2.8 0 0 1 4 4L8 20l-5 1ZM14 6l4 4"/></svg>
          </button>
          <button class="icon remove" title="Удалить" aria-label={'Удалить «'+row.build.name+'»'} onclick={()=>edit(row,true)}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/></svg>
          </button>
        </div>
      </div>
    {:else}
      <div class="empty">
        {#if saved.length}
          Билды не найдены
          <button onclick={reset}>Сбросить фильтры</button>
        {:else}
          Здесь появятся сохранённые билды.
        {/if}
      </div>
    {/each}
  </div>
</dialog>

<dialog class="prompt" bind:this={prompt} aria-labelledby="saved-build-action" onclose={()=>target=null}>
  {#if target}
    <form onsubmit={apply}>
      <h2 id="saved-build-action">{deleting?'Удалить билд?':'Переименовать билд'}</h2>
      {#if deleting}
        <strong>«{target.build.name}»</strong>
        <p>{target.id===current
          ?'Удалится только сохранённая версия. Текущий билд со всеми правками останется в редакторе как черновик.'
          :'Билд будет удалён из библиотеки. Отменить удаление нельзя.'}</p>
      {:else}
        <input bind:this={field} bind:value={title} aria-label="Новое название билда" required maxlength="80"/>
      {/if}
      {#if error}<p role="alert">{error}</p>{/if}
      <div class="actions">
        <button type="button" onclick={()=>prompt.close()}>Отмена</button>
        <button type="submit" class:remove={deleting} disabled={!deleting && !title.trim()}>
          {deleting?'Удалить':'Сохранить'}
        </button>
      </div>
    </form>
  {/if}
</dialog>

<style>
  dialog {
    margin:auto;width:min(820px,94vw);max-height:88vh;padding:26px 23px 20px;
    border:1px solid #c1a669;border-radius:4px;color:var(--paper);font:13px/1.4 Manrope,"Segoe UI",sans-serif;
    background:url('/wukong/archive/diadem.svg') top center/146px auto no-repeat,
      radial-gradient(ellipse at top,#23434480,transparent 68%),linear-gradient(125deg,#142c30,#09161c 75%);
    box-shadow:inset 0 0 0 3px #09171b,inset 0 0 0 4px #a88a524d,0 16px 70px #000b;
    overscroll-behavior:contain;color-scheme:dark;
  }
  dialog::backdrop {background:#010609b8}
  dialog.library[open] {display:flex;flex-direction:column;gap:14px;overflow:hidden}
  .heading,.actions,.meta {display:flex;align-items:center;gap:8px}
  .heading span {margin-right:auto;color:var(--dim);font-variant-numeric:tabular-nums}
  h2 {margin:0 6px 0 0;font:normal 24px/1.2 Georgia,serif;color:#f0d7a1;text-shadow:0 2px 6px #000b}
  dialog :is(button,input,select) {
    font:600 13px/1.4 Manrope,"Segoe UI",sans-serif;color:var(--paper);min-width:0;min-height:34px;
    border:1px solid var(--rim);border-radius:3px;padding:6px 12px;background:#08171cba;
    text-transform:none;letter-spacing:normal;box-shadow:none;
  }
  dialog :is(input,select) {width:100%;height:38px}
  dialog :is(button,select) {cursor:pointer}
  dialog button:hover:enabled,dialog select:hover {background:#423b29;color:#ffdfa1;border-color:var(--gold)}
  dialog :focus-visible {outline:2px solid var(--jade);outline-offset:-2px}
  dialog button:disabled {opacity:.55;cursor:default}
  dialog button.icon {display:grid;place-items:center;width:34px;padding:0;color:var(--gold);background:transparent;border-color:transparent}
  svg {width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
  .filters {display:grid;grid-template-columns:3fr 2fr;gap:10px}
  label {position:relative;min-width:0}
  label svg {position:absolute;left:11px;top:10px;color:var(--gold);pointer-events:none}
  label input {padding-left:37px}
  input::placeholder {color:var(--dim);font-weight:500}
  option {background:#0b2025}
  .entries {min-height:0;overflow:auto;overscroll-behavior:contain;border-block:1px solid var(--rim);
    scrollbar-width:thin;scrollbar-color:#ad925a #071414}
  .entry {display:grid;grid-template-columns:54px minmax(0,1fr) auto;align-items:center;gap:14px;padding:13px 10px}
  .entry+.entry {border-top:1px solid #ac925633}
  .entry:hover {background:#a18a5012}
  .entry.active {background:linear-gradient(100deg,#29605762,#1e4e4426);box-shadow:inset 2px 0 var(--jade)}
  .seal {display:grid;place-items:center;height:54px;border:1px solid #b39a67a8;border-radius:16px 3px;
    background:radial-gradient(ellipse,#265355,#08191e 75%);box-shadow:inset 0 0 0 3px #07171d}
  .seal img {width:50px;height:50px;object-fit:contain;filter:drop-shadow(0 3px 4px #0009)}
  .seal img:not([hidden])+span {display:none}
  .seal span {font:28px Georgia,serif;color:var(--gold)}
  strong {display:block;overflow-wrap:anywhere;font-size:15px;color:var(--paper)}
  .gear {margin:3px 0 5px;color:#c0d0cc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .meta {font-size:12px;color:var(--dim);flex-wrap:wrap;gap:3px 12px}
  .meta b {color:var(--jade)}
  .meta b.dirty {color:var(--gold)}
  dialog .open {color:#edd29f;min-width:98px;border-color:#b89a626e;background:linear-gradient(130deg,#6a57343d,#191e1e)}
  dialog .remove:hover:enabled,dialog button[type=submit].remove {border-color:#e49879;color:#ffc2ac;background:#542b24}
  .empty {display:grid;justify-items:center;gap:14px;padding:40px 10px;color:var(--dim)}
  dialog.prompt {width:min(440px,90vw);padding:30px 24px 24px}
  form {display:grid;gap:14px}
  form .actions {justify-content:flex-end}
  form p {margin:0;color:#c0d0cc;overflow-wrap:anywhere}
  form p[role=alert] {color:#f5a589}
  form button[type=submit]:not(.remove) {background:linear-gradient(115deg,#ddc28f,#be975d);color:#132126;font-weight:800}
  @media (max-width:680px) {
    .entry {grid-template-columns:54px minmax(0,1fr)}
    .actions {grid-column:2}
    .filters {grid-template-columns:1fr}
  }
</style>
