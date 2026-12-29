<script>
  import {onMount, tick} from 'svelte';
  import {tradeName as displayName, tradeMatches} from './trade-labels.mjs';

  let {data, busy = false, connected = false, confirmed = false, onplan, onpublish, onclose, onreset} = $props();

  const tabs = [
    {id:'items', label:'Инвентарь', icon:'inventory'},
    {id:'sets', label:'Прайм-комплекты', icon:'catalog'},
    {id:'plan', label:'План публикации', icon:'orders'}
  ];
  const stockFields = [
    ['total','Всего'], ['equipped','Экипировано'], ['reserved','В резерве'],
    ['listed','Выставлено'], ['available','Доступно']
  ];
  const reserveFields = [['manual','Ручной'], ['craft','Для крафта'], ['mastery','Для мастерства']];
  const limits = Array.from({length:40}, (_, i) => i + 1);
  const number = new Intl.NumberFormat('ru-RU');
  const pageSize = 32;
  const format = value => Number.isFinite(value) ? number.format(value) : '—';
  const rowId = row => (tab === 'sets' ? row?.slug : row?.key);
  const whole = value => value !== '' && value != null && Number.isSafeInteger(Number(value)) && Number(value) >= 0 && Number(value) <= 9999;
  function variant(row) {
    return [row.rank != null && 'Ранг ' + format(row.rank), row.charges != null && 'Заряды ' + format(row.charges)]
      .filter(Boolean).join(' · ');
  }

  let dialog;
  let scrollList = $state();
  let detailPane = $state();
  let tab = $state('items');
  let query = $state('');
  let filter = $state('all');
  let page = $state(0);
  let picked = $state('');
  let edit = $state(null);
  let working = $state(false);
  let error = $state('');

  const rows = $derived(data?.rows || []);
  const sets = $derived(data?.sets || []);
  const drafts = $derived(data?.drafts || []);
  const bundledKeys = $derived(new Set(sets.filter(set => set.choice === 'set')
    .flatMap(set => (set.parts || []).map(part => part.key).filter(Boolean))));
  const inPlan = row => row.planned > 0 || bundledKeys.has(row.key);
  const value = $derived(drafts.every(d => Number.isFinite(d.platinum_total)) ? drafts.reduce((n, d) => n + d.platinum_total, 0) : null);
  const counts = $derived({items:rows.length, sets:sets.length, plan:drafts.length});
  const matches = $derived.by(() => {
    const group = tab === 'sets' ? sets : rows;
    const visible = group.filter(row => {
      if (tab === 'items' && ((filter === 'planned' && !inPlan(row)) ||
        (filter === 'reserved' && !(row.reserved > 0)))) return false;
      return tradeMatches(row, query, variant(row));
    });
    if (tab === 'items' && filter === 'all') return [...visible.filter(inPlan), ...visible.filter(row => !inPlan(row))];
    return visible;
  });
  const pages = $derived(Math.ceil(matches.length / pageSize));
  const currentPage = $derived(Math.max(0, Math.min(page, pages - 1)));
  const visibleRows = $derived(matches.slice(currentPage * pageSize, (currentPage + 1) * pageSize));
  const active = $derived(visibleRows.find(row => rowId(row) === picked) || visibleRows[0]);
  const pending = $derived(busy || working);
  const locked = $derived(pending || edit !== null);
  const eligible = $derived(!locked && connected && data?.can_publish && drafts.length > 0);
  const validEdit = $derived(edit && (tab === 'sets'
    ? whole(edit.quantity) && (active?.known || Number(edit.quantity) === 0)
    : reserveFields.every(([key]) => whole(edit[key]))));

  onMount(() => {
    dialog.showModal();
    return () => { if (dialog?.open) dialog.close(); };
  });

  function resetView() {
    page = 0;
    picked = '';
    error = '';
    scrollList?.scrollTo(0,0);
    detailPane?.scrollTo(0,0);
  }
  function changeTab(next) {
    if (locked || next === tab) return;
    if (confirmed) onreset();
    tab = next;
    query = '';
    filter = 'all';
    resetView();
  }
  function turnPage(direction) {
    page = currentPage + direction;
    picked = '';
    scrollList?.scrollTo(0,0);
    detailPane?.scrollTo(0,0);
  }
  function selectRow(row) {
    picked = rowId(row);
    error = '';
    detailPane?.scrollTo(0,0);
  }
  function editReserve(key, raw) {
    if (confirmed) onreset();
    error = '';
    const original = tab === 'sets' ? {quantity:active.quantity} : {
      manual:active.manual, craft:active.craft, mastery:active.mastery, keep_last:active.keep_last
    };
    const next = {...(edit || original), [key]:raw};
    const same = Object.entries(original).every(([field, initial]) => field === 'keep_last'
      ? initial === next[field] : whole(next[field]) && Number(initial) === Number(next[field]));
    edit = same ? null : next;
  }
  async function calculate(patch, save = false) {
    if (pending) return;
    if (confirmed) onreset();
    error = '';
    working = true;
    const id = rowId(active);
    try {
      if (await onplan(patch)) {
        if (save) edit = null;
        if (tab !== 'plan' && id) {
          await tick();
          const index = matches.findIndex(row => rowId(row) === id);
          if (index >= 0) {
            picked = id;
            page = Math.floor(index / pageSize);
          }
        }
      } else {
        error = 'Не удалось обновить план. Проверьте данные и повторите.';
      }
    } catch {
      error = 'Не удалось обновить план. Повторите попытку.';
    } finally { working = false; }
  }
  function saveReserve(event) {
    event.preventDefault();
    if (!active || !validEdit || pending) return;
    const patch = tab === 'sets' ? {set:{slug:active.slug, quantity:Number(edit.quantity)}} :
      {item:{key:active.key, manual:Number(edit.manual), craft:Number(edit.craft),
        mastery:Number(edit.mastery), keep_last:edit.keep_last === true}};
    void calculate(patch, true);
  }
  function publish() {
    if (!eligible) return;
    tab = 'plan';
    onpublish();
  }
</script>

{#snippet platinum(amount)}
  {#if Number.isFinite(amount)}
    <span class="sp-price"><img src="./wukong/ui/platinum.png" alt="пл." />{format(amount)}</span>
  {:else}
    <span class="sp-missing" title="Нет подтверждённой цены">—</span>
  {/if}
{/snippet}

{#snippet saveButtons()}
  <div class="sp-save">
    {#if edit}<span>Есть изменения</span>
      <button type="button" disabled={pending} onclick={()=>{edit = null; error = '';}}>Отменить</button>
    {/if}
    <button class="sp-apply" type="submit" disabled={!validEdit || pending}>Сохранить резерв</button>
  </div>
{/snippet}

<dialog class="sp" bind:this={dialog} aria-labelledby="sp-title"
  oncancel={e=>{e.preventDefault(); if (!pending) onclose();}}>
  <header class="sp-head">
    <img class="sp-seal" src="./wukong/navigation/brand.png" alt="" />
    <h2 id="sp-title">Планировщик продаж</h2>
    <button type="button" class="sp-close" aria-label="Закрыть планировщик" title="Закрыть (Esc)" disabled={pending} onclick={onclose}>×</button>
  </header>

  <nav class="sp-tabs" aria-label="Разделы планировщика">
    {#each tabs as t (t.id)}
      <button class:current={tab === t.id} aria-pressed={tab === t.id} disabled={locked && tab !== t.id}
        onclick={()=>changeTab(t.id)}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><use href={'./wukong/archive/navigation.svg#tt-' + t.icon}></use></svg>
        <span>{t.label}</span><small>{format(counts[t.id])}</small>
      </button>
    {/each}
  </nav>

  {#if data?.warning || error}
    <div class="sp-alert" role="status">{[data?.warning, error].filter(Boolean).join(' ')}</div>
  {/if}

  {#if tab === 'plan'}
    <section class="sp-plan" aria-label="Позиции для публикации">
      <div class="sp-plan-head">
        <h3>{confirmed ? 'Проверьте перед публикацией' : 'Подготовленные объявления'}</h3>
        <div class="sp-limit">
          <label>Лимит позиций <select value={data?.limit ?? 12} disabled={pending}
            onchange={e=>{const limit = Number(e.currentTarget.value); e.currentTarget.value = String(data?.limit ?? 12); void calculate({limit});}}>
            {#each limits as option (option)}<option value={option}>{option}</option>{/each}
          </select></label>
          <button type="button" disabled={pending} onclick={()=>void calculate({})}>Пересчитать</button>
        </div>
      </div>
      {#if drafts.length}
        <div class="sp-plan-scroll">
          <table>
            <thead><tr><th>Предмет</th><th class="sp-num">Количество</th><th class="sp-num">За шт.</th><th class="sp-num">Сумма</th></tr></thead>
            <tbody>{#each drafts as d (d.key)}
              <tr><td><strong>{displayName(d)}{#if variant(d)}<em>{variant(d)}</em>{/if}</strong><small>{d.reason || 'Причина не указана'}</small></td>
                <td class="sp-num">{format(d.quantity)}</td><td class="sp-num">{@render platinum(d.platinum_per_unit)}</td>
                <td class="sp-num">{@render platinum(d.platinum_total)}</td></tr>
            {/each}</tbody>
          </table>
        </div>
      {:else}
        <p class="sp-empty">В плане пока нет объявлений. В разделах инвентаря и комплектов можно проверить резервы, цены и причины отбора.</p>
      {/if}
    </section>
  {:else}
    <div class="sp-columns">
      <section class="sp-list" aria-label={tab === 'sets' ? 'Список комплектов' : 'Список предметов'}>
        <div class="sp-tools">
          <label class="sp-search">
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
              <circle cx="8.5" cy="8.5" r="5.3"/><path d="m12.4 12.4 4.2 4.2"/>
            </svg>
            <input type="search" aria-label={tab === 'sets' ? 'Найти комплект' : 'Найти предмет во всём инвентаре'}
              placeholder={tab === 'sets' ? 'Найти комплект…' : 'Найти во всём инвентаре…'} bind:value={query}
              disabled={locked} oninput={resetView}/>
          </label>
          {#if tab === 'items'}
            <select aria-label="Показать позиции" bind:value={filter} disabled={locked} onchange={resetView}>
              <option value="all">Все позиции</option><option value="planned">В плане</option><option value="reserved">С резервом</option>
            </select>
          {/if}
        </div>
        <div class="sp-list-head"><span>{tab === 'sets' ? 'Комплект' : 'Предмет'}</span><span>{tab === 'sets' ? 'Собирается' : 'Доступно'}</span></div>
        <div class="sp-rows" bind:this={scrollList}>
          {#each visibleRows as row (rowId(row))}
            <button type="button" class="sp-row" class:current={rowId(row) === rowId(active)}
              aria-pressed={rowId(row) === rowId(active)} disabled={locked && rowId(row) !== rowId(active)} onclick={()=>selectRow(row)}>
              <span class="sp-glyph" class:included={tab==='sets' ? !!row.choice : inPlan(row)} aria-hidden="true">
                <svg viewBox="0 0 24 24"><use href={'./wukong/archive/navigation.svg#tt-' +
                  (tab==='sets'?'catalog':row.slug?.includes('relic')?'relics':row.rank!=null?'home':'inventory')}></use></svg>
              </span>
              <span class="sp-row-copy"><strong>{displayName(row)}{#if tab === 'items' && variant(row)}<em>{variant(row)}</em>{/if}</strong>
                <small>
                  {#if tab==='sets'}
                    {row.choice==='set'?'В плане целиком':row.choice==='parts'?'В плане по частям':row.known?'Состав известен':'Нужно уточнить состав'}
                  {:else}
                    {inPlan(row)?'В плане · ':''}Всего {format(row.total)} · В резерве {format(row.reserved)}
                  {/if}
                </small>
              </span>
              <span class="sp-qty" class:positive={row.available > 0}>{format(tab === 'sets' && !row.known ? null : row.available)}</span>
            </button>
          {:else}
            <p class="sp-empty">{query || filter !== 'all' ? 'Совпадений нет. Измените поиск или фильтр.' : tab === 'sets' ? 'В этом инвентаре не найдены прайм-комплекты.' : 'Нет данных об инвентаре.'}</p>
          {/each}
        </div>
        <div class="sp-pager"><span>Найдено <b>{format(matches.length)}</b></span>
          {#if pages > 1}
            <button aria-label="Предыдущая страница" disabled={locked || currentPage === 0} onclick={()=>turnPage(-1)}>‹</button>
            <span>{currentPage + 1} / {pages}</span>
            <button aria-label="Следующая страница" disabled={locked || currentPage + 1 >= pages} onclick={()=>turnPage(1)}>›</button>
          {/if}
        </div>
      </section>

      <section class="sp-detail" class:sp-set-detail={tab === 'sets'} bind:this={detailPane} aria-label={tab === 'sets' ? 'Оценка комплекта' : 'Остатки и резервы'}>
        {#if active}
          <div class="sp-detail-head">
            <span class="sp-kicker">{tab === 'sets' ? 'Оценка комплекта' : 'Карточка позиции'}</span>
            <h3>{displayName(active)}</h3>
            {#if tab === 'items' && variant(active)}<p>{variant(active)}</p>{/if}
          </div>
          {#if tab === 'items'}
            <dl class="sp-stock">
              {#each stockFields as [key, label] (key)}<div class:sellable={key === 'available'}><dt>{label}</dt><dd>{format(active[key])}</dd></div>{/each}
            </dl>
            <div class="sp-verdict" class:offered={inPlan(active)}>
              <strong>{active.planned > 0 ? 'В плане · ' + format(active.planned) + ' шт.' : bundledKeys.has(active.key) ? 'В плане · в составе комплекта' : 'Вне плана'}</strong>
              <span>{active.reason || 'Причина не указана'}</span>
            </div>
            <div class="sp-unit sp-quote"><span>Цена продажи за шт.</span>
              {#if Number.isFinite(active.price)}{@render platinum(active.price)}{:else}<span class="sp-missing">Нет цены</span>{/if}
              <button type="button" disabled={locked || !active.slug} onclick={()=>void calculate({refresh_item:active.key})}>Уточнить на WFM</button>
            </div>
            <form class="sp-form" onsubmit={saveReserve}>
              <h4>Резервы предмета</h4>
              <div class="sp-fields">
                {#each reserveFields as [key, label] (key)}
                  <label>{label}<input type="number" min="0" max="9999" step="1" required value={edit ? edit[key] : active[key]}
                    disabled={pending} oninput={e=>editReserve(key, e.currentTarget.value)}/></label>
                {/each}
              </div>
              <label class="sp-check" title="Экипированная или уже зарезервированная копия тоже учитывается"><input type="checkbox" checked={edit ? edit.keep_last : active.keep_last}
                disabled={pending} onchange={e=>editReserve('keep_last', e.currentTarget.checked)}/> Защитить последнюю копию</label>
              <div class="sp-unit"><span>Под выбранные комплекты</span><strong>{format(active.sets)} шт.</strong></div>
              {@render saveButtons()}
            </form>
          {:else}
            <div class="sp-comparison">
              <div class:chosen={active.choice === 'set'}><span>Комплект целиком</span><strong>{#if Number.isFinite(active.price)}{@render platinum(active.price)}{:else}<small class="sp-no-price">Нет цены</small>{/if}</strong></div>
              <div class:chosen={active.choice === 'parts'}><span>Продажа по частям</span><strong>{#if Number.isFinite(active.parts_price)}{@render platinum(active.parts_price)}{:else}<small class="sp-no-price">Нет цены</small>{/if}</strong></div>
            </div>
            <div class="sp-verdict" class:offered={!!active.choice}>
              <strong>{active.choice === 'set' ? 'Выбран комплект' : active.choice === 'parts' ? 'Выбраны части' : 'Решение по комплекту'}</strong>
              <span>{active.reason || 'Причина не указана'}</span>
            </div>
            <div class="sp-parts-head"><h4>Состав одного комплекта</h4><button type="button" disabled={locked}
              onclick={()=>void calculate({refresh_set:active.slug})}>Уточнить на WFM</button></div>
            {#if active.parts?.length}
              <table class="sp-parts"><thead><tr><th>Деталь</th><th class="sp-num">Нужно</th><th class="sp-num">Свободно</th><th class="sp-num">За шт.</th></tr></thead>
                <tbody>{#each active.parts as part, index (part.key || part.slug || index)}
                  <tr><td>{displayName(part)}</td><td class="sp-num">{format(part.required)}</td>
                    <td class="sp-num">{format(part.available)}</td><td class="sp-num">{@render platinum(part.price)}</td></tr>
                {/each}</tbody>
              </table>
            {/if}
            {#if !active.known || !active.parts?.length}<p class="sp-note">Полный состав не подтверждён.</p>{/if}
            <div class="sp-set-stock"><span>Доступно комплектов <b>{format(active.known ? active.available : null)}</b></span><span>Выставлено <b>{format(active.listed)}</b></span></div>
            <form class="sp-form sp-set-form" onsubmit={saveReserve}>
              <label class="sp-set-reserve">Оставить комплектов в резерве
                <input type="number" min="0" max="9999" step="1" required value={edit ? edit.quantity : active.quantity}
                  disabled={pending || (!active.known && !active.quantity)} title={!active.known && !active.quantity ? 'Сначала уточните состав на WFM' : undefined} oninput={e=>editReserve('quantity', e.currentTarget.value)}/>
              </label>
              {@render saveButtons()}
            </form>
          {/if}
        {:else}
          <p class="sp-empty">{tab === 'sets' ? 'Выберите комплект для сравнения.' : 'Выберите позицию для просмотра остатков.'}</p>
        {/if}
      </section>
    </div>
  {/if}

  <div class="sp-footer">
    <div class="sp-total"><span>Позиций <b>{format(drafts.length)}</b></span><i></i><span>На сумму <b>{@render platinum(value)}</b></span></div>
    <span class="sp-feedback" role="status">{pending ? 'Обновление…' : edit ? 'Сохраните или отмените резерв' : !connected ? 'Для публикации войдите на WFM' : confirmed ? 'Требуется подтверждение' : ''}</span>
    <button class="sp-publish" disabled={!eligible} onclick={publish}>{confirmed ? 'Подтвердить публикацию' : 'Проверить публикацию'}</button>
  </div>
</dialog>

<style>
  .sp {
    --gold: #efd099; --ink: #edf0e7; --muted: #b1c2c7; --edge: #4a6064;
    --jade: #9de0c4; --serif: Georgia, "Times New Roman", "Liberation Serif", serif;
    position: fixed; inset: 30px 0 0; margin: auto;
    width: min(1190px, calc(100vw - 56px)); height: min(755px, calc(100dvh - 78px));
    max-width: none; max-height: none; padding: 0; border: 1px solid #aa956d; border-radius: 4px;
    color: var(--ink); background: #102129; box-shadow: 0 22px 100px #02080dcf, 0 0 0 3px #16262a;
    overflow: hidden; color-scheme: dark; font: 14px/1.35 "Manrope", "Segoe UI", sans-serif;
    font-variant-numeric: tabular-nums; app-region: no-drag; -webkit-app-region: no-drag;
  }
  .sp[open] {display: flex; flex-direction: column;}
  .sp::backdrop {background: #020a10bf;}
  .sp button, .sp input, .sp select {font: inherit;}
  .sp button, .sp select, .sp input:not([type="checkbox"]) {border-radius: 2px;}
  .sp button {padding: 5px 10px; border: 1px solid #596864; color: var(--ink); background: #233740; box-shadow: none;}
  .sp button:hover:enabled {background: #32484d;}
  .sp button:disabled, .sp input:disabled, .sp select:disabled {opacity: .52;}
  .sp :is(button,input,select):focus-visible {outline: 2px solid #f7d893; outline-offset: -2px;}
  .sp :is(h2,h3,h4,p,dl,dd) {margin: 0;}
  .sp input, .sp select {min-width: 0; color: var(--ink); border: 1px solid #556b70; background: #0c1c23;}
  .sp select {padding: 5px 6px;}
  .sp-head {
    position: relative; display: flex; align-items: center; flex: none; gap: 12px; min-height: 72px;
    padding: 12px 24px; border-bottom: 1px solid #9a8256;
    background: url('/wukong/archive/grain.svg') 0 0/94px,radial-gradient(ellipse at 50% 140%,#42645a,#1b3337 48%,#0a1a21);
  }
  .sp-head::after {content: ""; position: absolute; width: 112px; height: 15px; bottom: -11px; left: calc(50% - 56px);
    z-index: 1; pointer-events: none; background: url('/wukong/archive/inlay.svg') center top / contain no-repeat;}
  .sp-seal {width: 48px; height: 48px; object-fit: contain;}
  .sp .sp-head h2 {max-width: calc(100% - 95px); color: #ffe4af; font: 400 32px/1.08 var(--serif);}
  .sp .sp-close {margin-left: auto; width: 32px; height: 32px; padding: 0; border-color: #928264; color: var(--gold);
    background: #14232bdd; font: 24px/1 "Segoe UI", sans-serif;}
  .sp-tabs {display: flex; align-items: stretch; justify-content:center; gap: 8px; padding: 0 18px; flex: none; min-height: 46px;
    border-bottom: 1px solid #556260; background: linear-gradient(#1b2e35,#16272d);}
  .sp-tabs button {display: inline-flex; gap: 9px; align-items: center; padding: 0 15px; min-width: 0;
    background: transparent; color: var(--muted); border: 0; border-radius: 0; border-bottom: 2px solid transparent;}
  .sp-tabs button.current {color: var(--gold); border-bottom-color: #d7b87e; background: linear-gradient(0deg,#82693a55,transparent);}
  .sp-tabs svg {width: 18px; height: 18px;}
  .sp-tabs small {color: inherit; font-size: 12px; padding: 1px 7px; background:#0c1a21ad; border:1px solid #b09b6755; border-radius:12px;}
  .sp-alert {flex: none; max-height: 15%; overflow: auto; padding: 7px 22px; text-align:center; background:linear-gradient(90deg,#1b292b,#443b2b,#1b292b); color: #f3d9ac;
    border-bottom: 1px solid #766245; font-size: 13px; overflow-wrap: anywhere;}
  .sp-columns {display: grid; grid-template-columns: minmax(0, .84fr) minmax(0, 1fr); flex: 1; min-height: 0;}
  .sp-list {display: flex; flex-direction: column; min-width: 0; min-height: 0; border-right: 1px solid #99825c; background: radial-gradient(ellipse at 0 0,#22393d,#0c1c24 70%);}
  .sp-tools {display: flex; flex: none; gap: 8px; align-items: stretch; padding: 15px 16px 12px;}
  .sp-tools select {max-width: 44%;}
  .sp-search {flex: 1; display: flex; align-items: center; min-width: 0; border: 1px solid #576d70; background: #0a1921; color: var(--muted);}
  .sp-search svg {width: 17px; height: 17px; margin-left: 9px; flex: none;}
  .sp .sp-search input {width: 100%; padding: 7px 8px; height: 34px; border: 0; background: transparent; font-size: 13px;}
  .sp-list-head, .sp-row {display: grid; grid-template-columns: minmax(0, 1fr) 78px; align-items: center; gap: 8px;}
  .sp-list-head {padding: 6px 21px; font-size: 11px; letter-spacing: .04em; color: var(--muted); text-transform: uppercase; color: var(--gold);}
  .sp-list-head span:last-child, .sp-qty {text-align: right;}
  .sp-rows, .sp-detail, .sp-plan-scroll {overflow: auto; overscroll-behavior: contain; scrollbar-width: thin; scrollbar-color: #667570 #102129;}
  .sp-rows {flex: 1; min-height: 0; scrollbar-gutter: stable; padding: 0 8px 0 14px;}
  .sp .sp-row {width: 100%; min-height: 58px; grid-template-columns: 39px minmax(0,1fr) auto; gap: 11px;
    margin-bottom: 5px; padding: 7px 13px 7px 10px; border: 1px solid #495a59; border-radius: 4px;
    background: linear-gradient(106deg,#263d42,#152930); text-align: left; font-size: 14px;}
  .sp .sp-row.current, .sp .sp-row.current:hover:enabled {background: linear-gradient(100deg,#22534d,#173437);
    border-color: #78cfb7; box-shadow: inset 0 0 15px #78e1be15;}
  .sp-glyph {display:grid;place-items:center;aspect-ratio:1;color:#d2c19a;
    background:radial-gradient(circle,#253f43,#0c1f26);border:1px solid #998361;border-radius:50%;}
  .sp-glyph svg {width:22px;height:22px;}
  .sp-glyph.included, .current .sp-glyph {color:var(--jade);border-color:#7bc9b2;box-shadow:0 0 12px #66d8bd38;}
  .sp-row-copy {min-width: 0;}
  .sp-row-copy strong, .sp-row-copy small {display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}
  .sp-row-copy strong {font-weight: 600; color: #e7e8da;}
  .current .sp-row-copy strong {color: #f7ddac;}
  .sp-row-copy em, .sp-plan em {font-size: 11px; margin-left: 7px; color: var(--muted); font-style: normal; font-weight: 400;}
  .sp-row-copy small {font-size: 12px; line-height: 1.4; color: var(--muted); margin-top: 2px;}
  .sp-qty {font-size:17px;font-weight: 600; color: var(--muted);}
  .sp-qty.positive {color: var(--jade);}
  .sp-pager {min-height: 35px; display: flex; flex: none; align-items: center; gap: 8px; padding: 4px 14px;
    border-top: 1px solid #415358; color: var(--muted); font-size: 12px;}
  .sp-pager span:first-child {margin-right: auto;}
  .sp-pager b, .sp-set-stock b {color: var(--ink);}
  .sp .sp-pager button {padding: 0; width: 26px; height: 24px; line-height: 16px; font-size: 20px;}
  .sp-detail {min-width: 0; padding: 17px 23px 20px; background:
    url('/wukong/archive/grain.svg') 0 0 / 94px repeat,
    radial-gradient(ellipse at 50% 0%,#31514d,#182e35 60%,#12242b);}
  .sp-detail-head {text-align:center;padding:0 5px 13px;position:relative;}
  .sp-detail-head::after {content:"";position:absolute;inset:auto 0 0;height:12px;
    background:url('/wukong/archive/flow.svg') center/40px auto no-repeat,
      linear-gradient(90deg,transparent,#bf9d65 43%,transparent 47% 53%,#bf9d65 57%,transparent) center/100% 1px no-repeat;}
  .sp-kicker {display: block; font-size: 10px; font-weight: 600; text-transform: uppercase; letter-spacing: .13em; color: #d0bf98;}
  .sp .sp-detail h3, .sp .sp-plan h3 {color: #f8dfac; font: 400 25px/1.14 var(--serif); margin: 4px 0 0; overflow-wrap: anywhere;}
  .sp-detail-head p {color: var(--muted); font-size: 12px; margin-top: 4px;}
  .sp .sp-stock {display: grid; grid-template-columns: repeat(5,minmax(0,1fr)); margin: 9px 0 11px; border:1px solid #857453; border-radius:4px; background:#0c1d24a8;}
  .sp-stock div {min-width: 0; display: flex; flex-direction: column; justify-content: center; gap: 3px; padding: 9px 5px; text-align: center;}
  .sp-stock div + div {border-left: 1px solid #495a5d;}
  .sp-stock dt, .sp-comparison div > span {color: var(--muted); font-size: 12px;}
  .sp-stock dd {font: 700 21px/1.15 "Manrope","Segoe UI",sans-serif; overflow-wrap: anywhere;}
  .sp-stock .sellable {background: linear-gradient(0deg,#24574e,#183735);}
  .sp-stock .sellable dd, .sp-stock .sellable dt {color: var(--jade);}
  .sp-verdict {display: grid; gap: 3px; padding: 9px 12px; border: 1px solid #b392605e; border-radius:4px; background:linear-gradient(100deg,#38352a99,#101e25aa); color: #e0dfd3; font-size: 13px; overflow-wrap: anywhere;}
  .sp-verdict strong {font-size: 13px; color: var(--gold);}
  .sp-verdict.offered {border-color: #84b59e; background: #152e30b3;}
  .sp-verdict.offered strong {color: var(--jade);}
  .sp-unit, .sp-set-stock, .sp-set-reserve, .sp-parts-head {display: flex; align-items: center; justify-content: space-between; gap: 10px;}
  .sp-unit {font-size: 13px; color: var(--muted); padding: 8px 0;}
  .sp-unit strong {font-weight: 500; color: var(--ink);}
  .sp-unit .sp-price {font-weight: 600; color: var(--gold);}
  .sp-quote {justify-content: flex-start;}
  .sp-quote button {margin-left: auto;}
  .sp-quote button, .sp-parts-head button, .sp-save button, .sp-limit button {font-size: 12px;}
  .sp-price {display: inline-flex; align-items: center; justify-content: flex-end; gap: 4px; white-space: nowrap;}
  .sp-price img {display: inline-block; height: 1em; width: 1em; object-fit: contain;}
  .sp-missing, .sp-note {color: var(--muted);}
  .sp h4 {font: 400 18px/1.2 var(--serif); color: var(--gold);}
  .sp-form {border-top: 1px solid #526467; margin-top: 5px; padding-top: 12px;}
  .sp-fields {display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 9px; margin-top: 8px;}
  .sp-fields label {display: grid; gap: 4px; font-size: 12px; color: var(--muted);}
  .sp input[type="number"] {width: 100%; padding: 5px 8px; height: 31px;}
  .sp-check {display: flex; align-items: center; gap: 7px; margin-top: 11px; font-size: 13px;}
  .sp-check input {width: 16px; height: 16px; margin: 0; accent-color: #d5b577;}
  .sp-save {display: flex; align-items: center; justify-content: flex-end; gap: 7px; margin-top: 6px;}
  .sp-save > span {margin-right: auto; color: var(--gold); font-size: 12px;}
  .sp .sp-apply {color: var(--gold); border-color: #897a5e; background: #393d33;}
  .sp-comparison {display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); gap: 8px; margin: 14px 0 10px;}
  .sp-comparison div {display: flex; flex-direction: column; gap: 3px; padding: 9px 12px; background: #12242c; border: 1px solid #526267;}
  .sp-comparison .chosen {border-color: #a38e65; background: linear-gradient(115deg,#34423c,#263738);}
  .sp-comparison strong {font-size: 23px; color: var(--gold); font-weight: 500;}
  .sp-no-price {color: var(--muted); font-size: 15px;}
  .sp-comparison .sp-price img {width: .77em; height: .77em;}
  .sp-parts-head {padding: 14px 0 6px;}
  .sp table {width: 100%; border-collapse: collapse;}
  .sp th {top: 0; padding: 6px; border-bottom: 1px solid #536367; background: #203339; color: var(--muted);
    font-size: 11px; font-weight: 500; letter-spacing: 0; text-align: left;}
  .sp td {padding: 6px; background: transparent; color: var(--ink); border-bottom: 1px solid #3c5156; font-size: 13px;}
  .sp .sp-num {text-align: right; white-space: nowrap;}
  .sp-parts th {position: static;}
  .sp-parts td:first-child {overflow-wrap: anywhere;}
  .sp-set-stock {flex-wrap: wrap; padding: 9px 0 3px; color: var(--muted); font-size: 12px;}
  .sp-set-reserve {color: var(--ink); font-size: 13px;}
  .sp .sp-set-reserve input {width: 68px;}
  .sp-note {padding: 5px 0; font-size: 12px;}
  .sp-plan {display: flex; flex-direction: column; flex: 1; min-height: 0; padding: 14px 20px 0; background: linear-gradient(110deg,#21343b,#14262e);}
  .sp-plan-head {display: flex; flex: none; justify-content: space-between; align-items: center; gap: 12px; padding-bottom: 12px;}
  .sp-limit, .sp-limit label {display: flex; align-items: center; gap: 8px; color: var(--muted); font-size: 13px;}
  .sp-plan-scroll {flex: 1; min-height: 0;}
  .sp-plan th, .sp-plan td {padding: 9px 11px;}
  .sp-plan th {position: sticky;}
  .sp-plan td {height: 48px;}
  .sp-plan td:first-child {max-width: 36vw; overflow-wrap: anywhere;}
  .sp-plan td strong, .sp-plan td small {display: block;}
  .sp-plan td small {font-size: 12px; color: var(--muted); margin-top: 3px;}
  .sp .sp-empty {padding: 23px 20px; color: var(--muted); font-size: 14px;}
  .sp-footer {display: flex; align-items: center; justify-content: space-between; gap: 13px; padding: 10px 20px;
    flex: none; border-top: 1px solid #8b7a59; background: url('/wukong/archive/diadem.svg') top center/120px auto no-repeat, linear-gradient(105deg,#21383a,#0c1e26);}
  .sp .sp-publish:disabled {background:#22373a;border-color:#867755;color:#d6c6a9;opacity:1;clip-path:none;}
  .sp-total {display: inline-flex; align-items: center; gap: 13px; flex-wrap: wrap; color: var(--muted); font-size: 13px;}
  .sp-total > span {display: inline-flex; align-items: center; gap: 6px;}
  .sp-total b {font-weight: 600; color: var(--gold); font-size: 17px;}
  .sp-total i {height: 16px; width: 1px; background: #687271;}
  .sp-feedback {margin-left: auto; color: var(--gold); text-align: right; font-size: 12px;}
  .sp .sp-publish {padding: 9px 19px; min-height: 38px; color: #261e14; font-weight: 650; border-color: #d1ad74;
    background: linear-gradient(110deg,#c59a62,#f1d39a 50%,#d6b073); clip-path: polygon(0 0,calc(100% - 7px) 0,100% 7px,100% 100%,7px 100%,0 calc(100% - 7px));}
  .sp .sp-publish:hover:enabled {background: linear-gradient(110deg,#d9af75,#fbe2ac 50%,#ebc184);}

  @media(max-width: 1150px), (max-height: 730px) {
    .sp {width: min(1130px,calc(100vw - 34px)); height: min(740px,calc(100dvh - 55px)); inset-block-start: 28px;}
    .sp-head {min-height: 60px; padding-block: 8px;}
    .sp .sp-head h2 {font-size: 28px;}
    .sp-seal {height: 33px; width: 25px;}
    .sp-tabs {min-height: 39px;}
    .sp-detail {padding: 12px 16px 15px;}
    .sp .sp-detail h3, .sp .sp-plan h3 {font-size: 22px;}
    .sp-tools {padding: 10px 12px;}
    .sp .sp-row {min-height: 48px; padding-block: 6px;}
    .sp .sp-stock {margin: 6px 0 8px;}
    .sp-stock div {padding-block: 6px;}
    .sp-stock dt {font-size: 11px;}
    .sp-stock dd {font-size: 18px;}
    .sp-form {padding-top: 9px;}
    .sp-footer {padding: 7px 15px;}
  }
  @media(max-height: 730px) {
    .sp-detail {padding-block:9px;}
    .sp-kicker {display:none;}
    .sp-unit {padding-block:5px;}
    .sp-check {margin-top:7px;}
    .sp-save {margin-top:2px;}
    .sp-verdict {padding-block:6px;gap:2px;}
    .sp-form {margin-top:2px;padding-top:6px;}
    .sp-comparison {margin: 8px 0 6px;}
    .sp-comparison div {padding: 5px 10px; gap: 1px;}
    .sp-comparison strong {font-size: 21px;}
    .sp-set-detail .sp-verdict {padding: 6px 10px; gap: 2px;}
    .sp-parts-head {padding: 7px 0 3px;}
    .sp-parts td, .sp-parts th {padding-block: 3px;}
    .sp-set-stock {padding-top: 6px;}
    .sp-set-form {display: flex; align-items: center; gap: 8px; padding-top: 6px;}
    .sp-set-reserve {min-width: 0; gap: 6px;}
    .sp .sp-set-reserve input {width: 57px; flex: none;}
    .sp-set-form .sp-save {margin: 0 0 0 auto; gap: 5px;}
    .sp-set-form .sp-save > span {display: none;}
    .sp-set-form .sp-save button {white-space: nowrap; padding-inline: 7px;}
  }
  @media(max-width: 780px) {
    .sp {width: calc(100vw - 16px);}
    .sp-columns {display: flex; flex-direction: column;}
    .sp-list {flex: 0 1 43%; border-right: 0; border-bottom: 1px solid #607074;}
    .sp-detail {flex: 1; min-height: 0;}
    .sp-tabs {padding-inline: 5px;}
    .sp-tabs button {padding-inline: 7px; gap: 4px;}
    .sp-feedback {max-width: 25%;}
    .sp-plan-head, .sp-footer {flex-wrap: wrap;}
  }
</style>
