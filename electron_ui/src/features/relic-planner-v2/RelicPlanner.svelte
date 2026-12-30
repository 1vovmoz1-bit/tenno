<script>
  import {relicArt, runeArt} from '../../relic-art.mjs';
  import { createRelicPlanner, gradeLabel, grades, legacyRequiem, matchesRelic, relicName } from './planner.mjs';

  let { snapshot, initialSquad = [], onwanted, controls } = $props();
  const metrics = [
    { key: 'platinum', label: 'Платина', summary: 'Платины в среднем' },
    { key: 'ducats', label: 'Дукаты', summary: 'Дукатов в среднем' },
    { key: 'wanted', label: 'Желанная награда', summary: 'Шанс получить желанную награду' },
  ];
  const decimals = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 });
  const timestamp = new Intl.DateTimeFormat('ru-RU', {
    day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC',
  });
  const number = value => value == null ? '—' : decimals.format(value);
  const percent = value => value == null ? '—' : number(value * 100) + ' %';
  let minute = $state(Math.floor(Date.now()/60000));
  $effect(() => {
    const timer=setInterval(()=>minute=Math.floor(Date.now()/60000),60000);
    return ()=>clearInterval(timer);
  });
  function priceNote(quote) {
    if (!quote) return 'Нет подтверждённой цены';
    if (quote.checked === null) return `${quote.source} · время проверки неизвестно`;
    const age = Math.max(0, minute - Math.floor(quote.checked / 60));
    const elapsed = age >= 1440 ? Math.floor(age/1440)+' дн.' : age>=60 ? Math.floor(age/60)+' ч' : age+' мин';
    const note = `${quote.source} · ${timestamp.format(quote.checked * 1000)} UTC` +
      (quote.future ? '' : ' · ' + (age ? elapsed+' назад' : 'только что'));
    if (quote.future) return note + ' · дата в будущем';
    if (quote.stale === null) return note + ' · актуальность неизвестна';
    return quote.stale ? note + ' · устарела' : note;
  }
  const playerName = i => i === 0 ? 'Моя реликвия' : `Игрок ${i + 1}`;
  const vaultLabel = status => status === true ? 'Вне ротации' : status === false ? 'В ротации' : 'Ротация неизвестна';

  let goal = $state('platinum');
  let chosen = $state('');
  let query = $state('');
  let rotation = $state('all');
  let showAll = $state(false);
  let inspecting = $state(0);
  let limit = $state(40);
  let listElement = $state();
  // Svelte derived overrides are local to the screen. A new input restores its own defaults.
  let initialWanted = $derived(snapshot?.wanted);
  let wanted = $derived(Array.isArray(initialWanted)
    ? [...new Set(initialWanted.filter(id => typeof id === 'string' && id.trim()))] : []);
  let slots = $derived(Array.isArray(initialSquad) ? initialSquad.slice() : []);
  let size = $derived(Array.isArray(initialSquad) ? initialSquad.length + 1 : 1);
  let squad = $derived(Array.from({ length: size - 1 }, (_, i) => slots[i]));
  // Re-evaluate an idle screen when the next quote expires, without polling.
  let refreshedAt = $state(0);
  const planRelics = createRelicPlanner();
  let plan = $derived(planRelics({ ...snapshot, wanted }, squad, Math.max(refreshedAt, Date.now() / 1000)));
  $effect(() => {
    if (plan.nextExpiry === null) return;
    const delay = Math.min(2147483647, Math.max(1, Math.ceil(plan.nextExpiry * 1000 - Date.now())));
    const timer = setTimeout(() => { refreshedAt = Date.now() / 1000; }, delay);
    return () => clearTimeout(timer);
  });
  let rewardNames = $derived(new Map(plan.tables.flatMap(t => t.rewards.map(r => [r.id, r.name]))));
  let ranks = $derived(plan.rankings[goal]);
  let positions = $derived(new Map(ranks.map((o, i) => [o.key, i + 1])));
  let excluded = $derived(plan.options.filter(o => !positions.has(o.key)));
  let unpriced = $derived(goal === 'platinum' ? excluded.filter(o => o.affordable) : []);
  let hiddenCount = $derived(excluded.length - unpriced.length);
  let matches = $derived.by(() => {
    const rows = [...ranks, ...(showAll || !ranks.length ? excluded : unpriced)];
    return rows.filter(o => (rotation === 'all' || rotation === String(o.vaulted))
      && matchesRelic(o.table, query));
  });
  let selected = $derived(matches.find(o => o.key === chosen) ?? matches[0]);
  let group = $derived(selected ? [selected.table, ...plan.allies] : []);
  let viewed = $derived(group[inspecting] ?? group[0]);
  let goalInfo = $derived(metrics.find(m => m.key === goal));
  let messages = $derived([...new Set([...plan.issues, ...(selected?.issues ?? [])])]);
  let quotes = $derived([...new Set(group.flatMap(t => t.rewards.filter(r => r.chance && r.quote)
    .map(r => priceNote(r.quote))))]);
  let stale = $derived(group.some(t => t.rewards.some(r => r.chance && r.quote?.stale)));

  function resetSelection() {
    chosen = '';
    inspecting = 0;
    limit = 40;
    listElement?.scrollTo(0, 0);
  }
  function setSize(value) {
    size = value;
    resetSelection();
  }
  function changeAlly(i, value) {
    const table = plan.tables.find(t => t.key === value);
    const next = slots.slice();
    next[i] = table ? { id: table.id, state: table.state } : undefined;
    slots = next;
    resetSelection();
  }
  function toggleReward(id) {
    wanted = wanted.includes(id) ? wanted.filter(entry => entry !== id) : [...wanted, id];
    onwanted?.(wanted);
    if (goal === 'wanted') resetSelection();
  }
</script>

{#snippet star(filled)}
  <svg class="star" viewBox="0 0 24 24" fill={filled ? 'currentColor' : 'none'} aria-hidden="true">
    <path d="M12 2.4l2.9 6.2 6.8.9-5 4.8 1.3 6.8-6-3.3-6 3.3 1.3-6.8-5-4.8 6.8-.9Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>
  </svg>
{/snippet}
{#snippet currency(metric)}
  {#if metric === 'wanted'}
    {@render star(true)}
  {:else}
    <img alt="" class="coin" src={metric === 'platinum' ? './wukong/ui/platinum.png' : './wukong/ui/ducats.png'}/>
  {/if}
{/snippet}
{#snippet gradeMark(state)}
  <svg class="grade" viewBox="0 0 36 36" aria-hidden="true">
    <path d="M18 1.5 31 16 18 34 5 16Z" stroke="currentColor" fill="#08171d" stroke-width="1.25"/>
    {#each Object.keys(grades) as level, index (level)}
      <path d="M10 15 18 5 26 15 18 19Z" transform={`rotate(${90*index} 18 17.5) scale(.71) translate(7.4 7.2)`}
        fill={index <= Object.keys(grades).indexOf(state) ? 'currentColor' : '#405158'} stroke="#0a161c"/>
    {/each}
    <path d="m18 13 3.5 4.5-3.5 5-3.5-5Z" fill="#faf2d9" stroke="#19282d"/>
  </svg>
{/snippet}

<section class="rp" aria-label="Планировщик реликвий">
  <header class="mast">
    {#if controls}{@render controls()}{:else}<h1>Планировщик реликвий</h1>{/if}
    <div class="balance">
      <svg viewBox="0 0 34 38" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true">
        <path d="M18 2 9 15l4 14 7 6 6-16Z M18 2l1 18 1 15m-1-15L9 15m10 5 7-1M8 21l-5-3 5 13 9 5m10-11 5-14-6 4"/>
      </svg>
      <span>Отголоски Бездны</span><strong>{number(plan.traces)}</strong>
    </div>
  </header>

  <div class="body">
    {#if !plan.tables.length && !plan.options.length}
      <div class="empty panel"><h2>Нет данных для планирования</h2>
        {#each messages as message (message)}<p>{message}</p>{/each}
      </div>
    {:else}
      <div class="squad panel">
        <div class="size">
          <h2>Состав отряда</h2>
          <div class="switch" role="group" aria-label="Размер отряда">
            {#each [1, 2, 3, 4] as n (n)}
              <button type="button" aria-pressed={size === n} onclick={() => setSize(n)}>{n === 1 ? 'Соло' : n}</button>
            {/each}
          </div>
        </div>
        {#if size === 1}
          <p>Одна реликвия за открытие. {selected?.state === 'Unrefinable'
            ? 'У всех восьми модов Реквием одинаковый шанс выпадения.'
            : 'Сравните улучшения с учётом запаса отголосков.'}</p>
        {:else}
          {#each squad as ally, i (i)}
            <label class="ally">
              <span>{playerName(i + 1)}</span>
              <select aria-label={playerName(i + 1)} value={JSON.stringify([ally?.id, ally?.state])}
                onchange={e => changeAlly(i, e.currentTarget.value)}>
                {#if !plan.tables.some(t => t.id === ally?.id && t.state === ally?.state)}
                  <option value={JSON.stringify([ally?.id, ally?.state])} disabled>
                    {ally?.id ? relicName(ally) + ' · нет данных' : 'Выберите реликвию'}
                  </option>
                {/if}
                {#each plan.tables as table (table.key)}
                  <option value={table.key}>{table.label}</option>
                {/each}
              </select>
            </label>
          {/each}
        {/if}
      </div>
      {#if !plan.options.length}
        <div class="empty panel"><h2>Расчёт недоступен</h2>
          {#each messages as message (message)}<p>{message}</p>{/each}
        </div>
      {:else}
        <div class="layout">
          <section class="ranking panel">
            <div class="tools">
              <h2>Рейтинг реликвий</h2>
              <select class="rotation" aria-label="Доступность в ротации" bind:value={rotation} onchange={resetSelection}>
                <option value="all">Все реликвии</option>
                <option value="false">В ротации</option>
                <option value="true">Вне ротации</option>
                <option value="null">Ротация неизвестна</option>
              </select>
              <label class="search">
                <svg width="16" height="16" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
                  <circle cx="7" cy="7" r="5.2"/><path d="m11 11 5 5"/>
                </svg>
                <input type="search" aria-label="Поиск реликвии или награды" placeholder="Реликвия или награда" bind:value={query}
                  oninput={resetSelection}/>
              </label>
            </div>
            <div class="goals" role="group" aria-label="Цель открытия">
              {#each metrics as metric (metric.key)}
                <button type="button" aria-pressed={goal === metric.key}
                  onclick={() => { goal = metric.key; resetSelection(); }}>
                  {@render currency(metric.key)} {metric.label}
                </button>
              {/each}
            </div>
            <div class="columns line" aria-hidden="true">
              <span>№</span><span>Реликвия</span><span>Отголоски</span>
              <span class:active={goal === 'platinum'}>Платина</span>
              <span class:active={goal === 'ducats'}>Дукаты</span>
              <span class:active={goal === 'wanted'}>Шанс</span>
            </div>
            <div class="rows" bind:this={listElement}>
              {#each matches.slice(0, limit) as row (row.key)}
                {@const ranked = positions.has(row.key)}
                <button class="line result" type="button" class:outside={!ranked} aria-pressed={selected?.key === row.key}
                  title={[`В наличии — ${row.table.name} ×${row.quantity} · ${gradeLabel(row.from)}.`, ...row.issues].join(' ')} onclick={() => { chosen = row.key; inspecting = 0; }}>
                  <span class="rank">{ranked ? positions.get(row.key) : '—'}</span>
                  <span class="relic" data-grade={row.state}>
                    {#if relicArt(row.table)}<img class="orb" width="32" height="32" src={relicArt(row.table)} alt=""/>{/if}
                    <span><b>{row.table.name}</b> <small>×{row.quantity}</small>
                      <span class="subtitle">{#if row.state !== 'Unrefinable'}{@render gradeMark(row.state)}{/if}{gradeLabel(row.state)}{row.vaulted ? ' · Вне ротации' : ''}</span>
                    </span>
                  </span>
                  <span class:danger={!row.affordable}>{row.cost === 0 ? 'Без затрат' : row.cost}</span>
                  <span class:active={goal === 'platinum'}>
                    {number(row.platinum)}
                    {#each row.priceWarnings as warning (warning)}<small class="price-note">{warning}</small>{/each}
                  </span>
                  <span class:active={goal === 'ducats'}>{number(row.ducats)}</span>
                  <span class:active={goal === 'wanted'}>{percent(row.wanted)}</span>
                </button>
              {:else}
                <p class="hint">Совпадений нет. Измените фильтр или запрос.</p>
              {/each}
              {#if matches.length > limit}
                <button type="button" class="more" onclick={() => limit += 40}>Ещё варианты · {matches.length - limit}</button>
              {/if}
            </div>
            <div class="counts">
              <span>В рейтинге {ranks.length} из {plan.options.length}</span>
              {#if hiddenCount > 0 && ranks.length}
                <button type="button" aria-pressed={showAll} onclick={() => { showAll = !showAll; if (!showAll) resetSelection(); }}>
                  {showAll ? 'Скрыть остальные' : 'Показать остальные'} · {hiddenCount}
                </button>
              {:else if !ranks.length}
                <span class="danger">Все варианты вне рейтинга</span>
              {/if}
            </div>
          </section>

          {#if selected}
            <section class="detail panel" aria-label="Выбранное открытие">
              <div class="hero">
                <div class="seal" data-grade={selected.state} aria-hidden="true">
                  <img src={relicArt(selected.table) || './wukong/navigation/relics.png'} alt=""/>
                </div>
                <div class="summary">
                  <span class="eyebrow">{positions.has(selected.key) ? 'Ваша реликвия' : 'Вне рейтинга'}</span>
                  <h2>{selected.table.name}</h2>
                  <p>{gradeLabel(selected.state)} · {legacyRequiem(selected.id) ? 'У Палладино' : vaultLabel(selected.vaulted)}</p>
                </div>
                <div class="payout" aria-live="polite">
                  <strong>{@render currency(goal)} {goal === 'wanted' ? percent(selected.wanted) : number(selected[goal])}</strong>
                  <span>{goal === 'platinum' && stale ? 'По устаревшим ценам' : goalInfo.summary}</span>
                </div>
              </div>
              <div class="cost">
                {#if selected.state === 'Unrefinable'}
                  <span>Открывается без отголосков Бездны</span>
                {:else}
                  <span>{grades[selected.from]}{selected.cost ? ' → ' + grades[selected.state] : ' · Без улучшения'}</span>
                  <b class:danger={!selected.affordable}>
                    {selected.cost ? '−' + selected.cost : '0'} отг.{selected.affordable && plan.traces !== null ? ' · Остаток ' + (plan.traces - selected.cost) : ''}
                  </b>
                {/if}
              </div>
              {#if messages.length}
                <div class="warnings" role="status">
                  {#if messages.length > 2 && selected.table.id.startsWith('Requiem ')}
                    {#key selected.key}
                      <details>
                        <summary>Ограничения расчёта · {messages.length}</summary>
                        {#each messages as message (message)}<p>{message}</p>{/each}
                      </details>
                    {/key}
                  {:else}
                    {#each messages as message (message)}<p>{message}</p>{/each}
                  {/if}
                </div>
              {/if}
              <div class="drops">
                <div class="drop-title">
                  <h2>Награды</h2>
                  {#if group.length > 1}
                    <select aria-label="Чьи награды показать" bind:value={inspecting}>
                      {#each group as entry, i (i)}
                        <option value={i}>{playerName(i)} · {entry.name}</option>
                      {/each}
                    </select>
                  {/if}
                </div>
                {#if viewed?.rewards.length}
                  <div class="loot columns">
                    <span>Предмет</span><span>Шанс</span><span>Платина</span><span>Дукаты</span>
                  </div>
                  {#each viewed.rewards as reward, i (i)}
                    <div class="loot reward">
                      <div class="name">
                        <button class="wish" type="button" aria-label={'Желанная награда · ' + reward.name}
                          title={reward.unmapped ? 'Неизвестный предмет' : reward.wanted ? 'Убрать из желанных' : 'Добавить в желанные'}
                          aria-pressed={reward.wanted} disabled={reward.unmapped && !reward.wanted}
                          onclick={() => toggleReward(reward.id)}>{@render star(reward.wanted)}</button>
                        {#if runeArt(reward)}<img src={runeArt(reward)} width="24" height="24" alt=""/>{/if}
                        <span>{reward.name}</span>
                      </div>
                      <span>{number(reward.chance)} %</span>
                      <span title={priceNote(reward.quote)} class:danger={reward.quote?.stale !== false}>{number(reward.platinum)}</span>
                      <span>{number(reward.ducats)}</span>
                    </div>
                  {/each}
                {/if}
                <div class="notes">
                  <details class="wishes">
                    <summary>Желанные награды · {wanted.length}</summary>
                    {#each wanted as id (id)}
                      <button type="button" aria-label={'Убрать из желанных · ' + (rewardNames.get(id) ?? 'Неизвестная награда')}
                        onclick={() => toggleReward(id)}>{@render star(true)} {rewardNames.get(id) ?? 'Неизвестная награда'}</button>
                    {:else}
                      <p>Пока ничего не выбрано.</p>
                    {/each}
                  </details>
                  <span>Отметьте нужное звездой</span>
                </div>
              </div>
              <div class="source" class:danger={stale}>
                {#if quotes.length > 1}
                  <details><summary>Источники и время цен · {quotes.length}{stale ? ' · Есть устаревшие' : ''}</summary>
                    {#each quotes as note (note)}<p>{note}</p>{/each}
                  </details>
                {:else}
                  {quotes[0] ?? 'Нет цен с подтверждённым источником и временем.'}
                {/if}
              </div>
            </section>
          {/if}
        </div>
      {/if}
    {/if}
    <footer>За открытие выбирается одна награда. Для каждой цели рейтинг учитывает лучший выбор из выпавших предметов.</footer>
  </div>
</section>

<style>
  .rp {
    --gold: var(--tt-gold, #f3cd86);
    --ivory: var(--tt-heading, #f8dfac);
    --jade: var(--tt-jade, #88e0c3);
    --muted: var(--tt-muted, #b1c2c7);
    --rim: #65757066;
    --serif: var(--tt-serif, Georgia, "Times New Roman", "Liberation Serif", serif);
    --gap: clamp(12px, 1.15vw, 18px);
    --edge: clamp(14px, 1.8vw, 28px);
    container-type: inline-size;
    color: #f4ead5;
    background: linear-gradient(#07151b38,#07171bbd 95px,#07171bd9 45%,#07171b88),
      url('/wukong/hero/archive-dusk.webp') 46% top/cover no-repeat,#08151c;
    color-scheme: dark;
    font: 14px/1.35 var(--tt-ui, "Segoe UI", Arial, sans-serif);
    font-variant-numeric: tabular-nums;
    min-width: 0;
  }
  .rp *, .rp *::before, .rp *::after { box-sizing: border-box }
  h1, h2, p { margin: 0 }
  h1, h2 { font: 400 clamp(19px, 1.6cqw, 24px)/1.2 var(--serif); color: var(--ivory) }
  button, select, input {
    min-width: 0; margin: 0; padding: 0; font: inherit; color: inherit;
    border: 0; background: none; box-shadow: none; border-radius: 0;
    text-transform: none; letter-spacing: normal;
  }
  button, select, summary { cursor: pointer }
  button:disabled { cursor: default; opacity: .5 }
  button:focus-visible, select:focus-visible, input:focus-visible, summary:focus-visible {
    outline: 2px solid var(--gold); outline-offset: -2px;
  }
  .mast, .balance, .size, .switch, .ally, .tools, .search, .goals, .goals button, .counts,
  .relic, .cost, .drop-title, .name, .notes, .wishes button, .payout strong { display: flex; align-items: center }
  .mast, .tools, .counts, .cost, .drop-title, .notes { justify-content: space-between; gap: 10px }
  .mast {
    min-height: clamp(68px, 9.6vh, 100px); position: relative; padding: 12px var(--edge);
    background: linear-gradient(90deg, #0a171bf0, #0a181fcb 25%, #0b242542 53%, #122c3360 65%, #0a141bf2);
  }
  .mast::after {
    content: ''; position: absolute; inset: auto 0 0; height: 17px; transform: rotate(180deg); pointer-events: none;
    background: url('/wukong/archive/inlay.svg') 50% -2px/138px auto no-repeat,
      linear-gradient(90deg, #7a623e, #c9ad72, #e7d4a3, #ae8f57, #75583a) top/100% 1px no-repeat;
  }
  h1 { font-size: clamp(27px, 2.45cqw, 36px); text-shadow: 0 2px 6px #030809; display: flex; align-items: center; gap: 13px }
  h1::before { content: ''; width: 23px; height: 32px; flex: none; background: url('/wukong/archive/wax.svg') center/contain no-repeat }
  .balance { gap: 10px; text-shadow: 0 2px 5px #02070b }
  .balance svg { color: var(--jade); width: 27px }
  .balance strong { font: 28px/1 var(--serif); color: var(--jade) }
  .body { padding: var(--gap) var(--edge) 10px; max-width: 1640px; margin: auto }
  .panel {
    background: url('/wukong/archive/grain.svg') 0 0/94px 94px repeat,
      linear-gradient(120deg, #22363e, #14252e 55%, #101e27);
    border-radius: 4px; box-shadow: inset 0 1px #e6debb30, inset 0 -1px #000b, inset 0 0 0 1px #82959c66, 0 3px 7px #0007;
    min-width: 0;
  }
  .squad { display: flex; align-items: center; gap: var(--gap); padding: 15px 20px; margin-bottom: var(--gap) }
  .size { gap: 18px; padding-right: var(--gap); border-right: 1px solid #82765788; flex: none }
  .squad p { color: var(--muted) }
  .switch { background: #0c1920; border: 1px solid #4d6064; border-radius: 3px; overflow: hidden }
  .switch button { min-width: 39px; padding: 8px 11px; color: #dbdcd0 }
  .switch button + button { border-left: 1px solid #44595d }
  .switch button[aria-pressed=true] {
    color: #261b11; background: linear-gradient(125deg,#d9af6d,#f4d89f 46%,#d1a569); font-weight: 600;
  }
  .switch button[aria-pressed=false]:hover, .goals button:hover, .result:hover { background-color: #31555b80 }
  .ally { flex: 1 1 0; gap: 10px; min-width: 0; color: var(--muted); font-size: 13px }
  .ally span { flex: none }
  select, .search { border: 1px solid #53656a; background: #0b1b23; border-radius: 2px; color: #ede7d7 }
  select { min-height: 36px; width: 100%; padding: 4px 8px; text-overflow: ellipsis }
  .layout { display: grid; grid-template-columns: minmax(0, 1.36fr) minmax(0, 1fr); gap: var(--gap); align-items: start }
  .ranking { padding: 0 var(--gap) }
  .tools { min-height: 65px; padding: 0 2px }
  .rotation { margin-left: auto; width: min(31%, 172px); font-size: 13px }
  .search { width: min(33%, 210px); position: relative }
  .search svg { position: absolute; left: 10px; color: var(--muted) }
  .search input { width: 100%; padding: 8px 7px 8px 33px; font-size: 13px }
  .search input::placeholder { color: #9fb3bb }
  .goals { border-block: 1px solid #77807977; background: #0a1a21a3 }
  .goals button {
    justify-content: center; gap: 8px; padding: 12px 5px; flex: 1 1 auto;
    font-weight: 500; color: #c6d6d9; border-bottom: 2px solid transparent;
  }
  .goals button[aria-pressed=true] { border-color: var(--gold); color: var(--ivory); background: linear-gradient(#1b383b, #214b49) }
  .coin, .star { width: 19px; height: 19px; object-fit: contain; flex: none }
  .goals .star, .wishes button, .wish[aria-pressed=true] { color: var(--gold) }
  .line, .loot { display: grid; align-items: center; width: 100%; text-align: right }
  .line { grid-template-columns: 5.2% minmax(0,1fr) 14% 14% 13% 14%; padding: 0 12px 0 0; gap: 4px }
  .line > :first-child { text-align: center }
  .line > :nth-child(2), .loot > :first-child { text-align: left }
  .columns { color: var(--muted); font-size: 12px; min-height: 37px; border-bottom: 1px solid #8a937f55 }
  .active { color: var(--gold) }
  .rows { max-height: clamp(290px, 55vh, 640px); overflow-y: auto; scrollbar-color: #7d8580 #101e24; scrollbar-width: thin }
  .result { min-height: clamp(48px, 5.65vh, 58px); border-bottom: 1px solid #71898b36; position: relative; color: #e4e9e2 }
  .result:nth-child(even):not(:hover) { background-color: #030d121f }
  .result[aria-pressed=true] {
    background: linear-gradient(95deg, #194c4a, #1b3f42c7 62%, #18373a);
    box-shadow: inset 3px 0 var(--gold), inset 0 1px #d1b67788, inset 0 -1px #ab8657ad;
  }
  .result .active { font-weight: 650; font-size: 16px }
  .result > :nth-child(3):not(.danger), .rank, small, .subtitle { color: var(--muted); font-size: 12px }
  .relic { gap: 10px; min-width: 0; overflow-wrap: anywhere; padding: 5px 0 }
  .relic b { font-size: 15px; font-weight: 600; color: #f5ebd6 }
  .result .price-note { display: block; color: #ffb18c; font-size: 11px; font-weight: 400; line-height: 1.15; overflow-wrap: anywhere }
  .relic small { margin-left: 4px }
  .subtitle { display: block; margin-top: 1px }
  .orb { flex:none }
  .grade { vertical-align: middle; margin-right: 3px; width: 14px; color: #c79974 }
  [data-grade=Exceptional] .grade { color: #a1c9da }
  [data-grade=Flawless] .grade { color: var(--jade) }
  [data-grade=Radiant] .grade { color: var(--gold) }
  .outside .rank, .rp .danger { color: #ffb18c }
  .counts { min-height: 44px; color: var(--muted); font-size: 12px }
  .counts button, .more { color: var(--gold); padding-block: 9px }
  .counts button:hover, .more:hover { text-decoration: underline }
  .detail { position: relative; overflow: hidden }
  .hero {
    display: grid; grid-template-columns: 26% minmax(0, 1fr) minmax(0, 30%); gap: 10px; align-items: center;
    min-height: clamp(115px, 15vh, 146px); padding: 18px var(--gap) 16px 7px;
    background: url('/wukong/archive/diadem.svg') top -3px center/126px auto no-repeat,
      url('/wukong/archive/grain.svg') 0 0/94px repeat,linear-gradient(97deg,#263f40eb,#10242aee);
    border: 1px solid #94845f88; border-radius: 4px 4px 0 0;
  }
  .seal { display: grid; place-items: center; aspect-ratio: 1.86; background: url('/wukong/archive/aureole.svg') center/contain no-repeat }
  .seal img { width: min(76%,80px); margin-top: 3%; filter: drop-shadow(0 0 10px #f4c77866) }
  .eyebrow { font-size: 10.5px; text-transform: uppercase; color: var(--jade); letter-spacing: .12em }
  .summary h2 { font-size: clamp(26px, 2.2cqw, 34px); margin-block: 3px; overflow-wrap: anywhere }
  .summary p, .payout span { color: #bfced1; font-size: 12px }
  .payout { text-align: right; padding-left: 9px; border-left: 1px solid #b4986b70 }
  .payout strong { font: 400 clamp(24px, 2.2cqw, 34px)/1.23 var(--serif); color: var(--gold); gap: 7px; justify-content: end }
  .payout .coin { width: 24px; height: 24px }
  .cost { font-size: 13px; padding: 12px var(--gap); border-bottom: 1px solid var(--rim); background: #0c1a21a8 }
  .cost b { color: var(--jade); font-weight: 500; text-align: right }
  .drops { padding: 0 var(--gap) }
  .drop-title { padding: 17px 0 8px }
  .drop-title select { width: auto; max-width: 65%; font-size: 13px; min-height: 32px }
  .loot { grid-template-columns: minmax(0, 1fr) 15% 13% 13%; gap: 6px; padding-right: 3px }
  .loot.columns > :first-child { padding-left: 32px }
  .reward { min-height: clamp(43px, 5.45vh, 55px); border-bottom: 1px solid #6e8b8b33; padding-block: 5px; font-size: 13.5px }
  .name { gap: 5px; overflow-wrap: anywhere }
  .wish { flex: none; width: 27px; height: 31px; display: grid; place-items: center; color: #8ca4aa }
  .wish:hover { color: var(--gold) }
  .wish .star, .notes .star { width: 16px; height: 16px }
  .reward > :nth-child(2) { color: var(--jade) }
  .reward > :nth-child(4) { color: #edd19a }
  .notes, .source, footer { font-size: 12px; color: var(--muted) }
  .notes { min-height: 47px; flex-wrap: wrap; padding: 8px 5px }
  .wishes summary { color: var(--gold); padding-block: 4px }
  .wishes button { gap: 8px; padding-block: 5px; text-align: left; overflow-wrap: anywhere }
  .wishes button:hover { text-decoration: line-through }
  .wishes[open] { width: 100% }
  .source { background: #08182088; padding: 12px var(--gap); border-top: 1px solid var(--rim); overflow-wrap: anywhere }
  .source p { padding-top: 6px }
  .warnings { padding: 12px var(--gap); background: #352a20ab; color: #fcd2a4; font-size: 13px; overflow-wrap: anywhere }
  .warnings p + p { margin-top: 5px }
  footer { margin-top: 12px; line-height: 1.5 }
  .empty { text-align: center; padding: 68px 15px; display: grid; gap: 9px; color: var(--muted) }
  .hint { margin: 24px 12px; color: var(--muted) }
  @container (max-width: 1260px) {
    .squad { padding: 12px 16px }
    .size { gap: 8px; flex-direction: column; align-items: start }
    .size h2 { font: 13px/1.1 'Segoe UI', sans-serif; color: var(--muted) }
    .switch button { min-width: 33px; padding: 7px 9px }
    .ally { flex-direction: column; align-items: stretch; gap: 6px }
    .hero { grid-template-columns: 21% minmax(0, 1fr) 31%; padding-right: 12px; gap: 6px }
    .line { grid-template-columns: 5% minmax(0, 1fr) 14% 13% 12% 14%; font-size: 13px }
    .orb { width: 28px; height: 28px }
    .relic { gap: 5px }
    .result .active { font-size: 14px }
    .layout { grid-template-columns: minmax(0, 1.28fr) minmax(0, 1fr) }
    .loot { grid-template-columns: minmax(0, 1fr) 15.5% 15% 13%; gap: 3px }
    .reward { font-size: 13px }
    .line.columns, .loot.columns { font-size: 11.5px }
    .cost { font-size: 12px }
  }
  @media (max-height: 795px) {
    .mast { min-height: 60px }
    .squad { padding: 8px 13px; margin-bottom: 10px }
    .body { padding-block: 10px 6px }
    .hero { min-height: 91px; padding-block: 11px 9px }
    .summary h2 { font-size: 24px; margin: 0 }
    .cost { padding-block: 7px }
    .tools { min-height: 50px }
    .goals button { padding-block: 8px }
    .columns { min-height: 29px }
    .rows { max-height: clamp(256px, calc(100vh - 344px), 445px) }
    .counts { min-height: 35px }
    .drop-title { padding-block: 8px 5px }
    .reward { min-height: 37px; padding-block: 2px }
    .notes { min-height: 34px; padding-block: 3px }
    .source { padding-block: 8px }
    footer { margin-top: 8px; font-size: 11px }
  }
  @container (max-width: 980px) {
    .layout { grid-template-columns: minmax(0, 1fr) }
    .rows { max-height: 310px }
    .hero { grid-template-columns: 130px 1fr 30%; gap: 15px }
    .squad { flex-wrap: wrap }
    .size { width: 100%; flex-direction: row; justify-content: space-between; border: none; padding: 0 }
    .size h2 { font: 20px var(--serif); color: var(--ivory) }
    .ally { flex-basis: 185px }
  }
  @container (max-width: 600px) {
    .mast { flex-direction: column; align-items: start }
    .tools { flex-wrap: wrap; padding-block: 10px }
    .tools h2 { width: 100% }
    .rotation, .search { width: 47%; margin: 0 }
    h1 { font-size: 23px }
    .balance strong { font-size: 20px }
    .balance svg { width: 20px }
    .goals button { font-size: 12px; gap: 3px }
    .goals .coin, .goals .star, .grade, .seal { display: none }
    .line { padding-right: 4px; grid-template-columns: minmax(0, 1fr) repeat(4, 17%); gap: 1px }
    .line > :first-child { display: none }
    .line.columns { font-size: 10px }
    .subtitle, .result > :nth-child(3) { font-size: 10.5px }
    .result, .result .active, .reward { font-size: 12px }
    .hero { grid-template-columns: 1fr 40%; padding: 16px }
  }
</style>
