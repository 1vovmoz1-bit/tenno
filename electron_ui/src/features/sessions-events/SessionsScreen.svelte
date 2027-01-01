<script>
  import { onMount, untrack } from 'svelte';
  import { call } from '../planning-bridge.mjs';
  import EventSettings from './EventSettings.svelte';

  let { clockNow, world, gameSettings=null } = $props();
  const number = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 });
  const date = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' });
  const time = new Intl.DateTimeFormat('ru-RU', { timeStyle: 'short' });
  const format = value => Number.isFinite(value) ? number.format(value) : '—';
  const stamp = seconds => Number.isFinite(seconds) ? date.format(seconds * 1000) : '—';
  const pad = x => String(x).padStart(2, '0');

  function duration(seconds, days = false) {
    if (!Number.isFinite(seconds)) return '—';
    const value = Math.max(0, Math.floor(seconds));
    const prefix = days && value >= 86400 ? Math.floor(value / 86400) + ' д ' : '';
    const hours = Math.floor((days ? value % 86400 : value) / 3600);
    return prefix + pad(hours) + ':' + pad(Math.floor(value / 60) % 60) + ':' + pad(value % 60);
  }

  let data = $state.raw(null), action = $state(''), failure = $state('');
  let editing = $state(false), draft = $state(null), shown = $state(10);
  let generation = 0, pending = false;
  const saving = $derived(!!action && action !== 'snapshot');
  const current = $derived(data?.current);
  const running = $derived(current?.status === 'running');
  const elapsed = $derived(current && Number.isFinite(current.active_seconds)
    ? current.active_seconds + (running ? Math.max(0, clockNow - data.now) : 0) : null);
  const rate = $derived(running
    ? elapsed > 0 && Number.isFinite(current.revenue) ? current.revenue * 3600 / elapsed : null
    : current?.per_hour);
  const loot = $derived(draft ?? String(current?.loot ?? ''));
  const valid = $derived(/^\d{0,9}$/.test(loot));
  const changed = $derived(loot !== String(current?.loot ?? ''));
  const today = $derived(Math.floor(clockNow / 86400));
  const baro = $derived(data?.calendar.find(row => row.key === 'baro')?.expiry);
  const due = $derived(baro > data?.now && clockNow >= baro);

  // A foreground write supersedes an older read. Coalesce background refreshes
  // during either operation and never replay a failed write automatically.
  async function send(command, fields = {}) {
    if (!window.tenno?.call) { failure = 'Сессии доступны в приложении Tenno Trade.'; return; }
    if (action && command === 'snapshot') { pending = true; return; }
    if (saving) return;
    const token = ++generation;
    action = command;
    failure = '';
    try {
      const next = await call('sessions_events', { action: command, ...fields });
      if (token !== generation) return;
      if (command === 'loot' || next.current?.id !== current?.id) draft = null;
      if (command === 'settings') editing = false;
      data = next;
    } catch (error) {
      if (token === generation) failure = error?.message || 'Не удалось получить данные сессии.';
    } finally {
      if (token === generation) {
        action = '';
        if (pending) { pending = false; void send('snapshot'); }
      }
    }
  }

  onMount(() => {
    const unsubscribe = window.tenno?.onBackend?.(event => {
      if (event.event === 'game_trade' || event.event === 'sessions_changed') void send('snapshot');
    });
    return () => { generation++; unsubscribe?.(); };
  });

  $effect(() => {
    void world; void today;
    untrack(() => { void send('snapshot'); });
  });
  $effect(() => {
    if (due) untrack(() => { void send('snapshot'); });
  });
</script>

{#snippet money(value)}
  <span class="amount">{format(value)}{#if Number.isFinite(value)}<img src="./wukong/ui/platinum.png" alt="пл."/>{/if}</span>
{/snippet}

<section class="sessions-screen" aria-label="Сессии и события">
  {#if failure}
    <p class="failure" role="alert">{failure} <button onclick={() => send('snapshot')}>Обновить данные</button></p>
  {/if}
  {#if !data}
    {#if !failure}<p role="status">Загружаю сессии и календарь…</p>{/if}
  {:else}
    <div class="columns">
      <section class="session">
        <header>
          <h2>Текущая сессия</h2>
          <span class="status" class:running role="status">{!current ? 'Не начата' : running ? 'Активна' : 'На паузе'}</span>
        </header>
        <div class="chronometer">
          <div class="clock">
            <svg viewBox="0 0 64 64" aria-hidden="true">
              <circle cx="32" cy="32" r="28"/>
              <circle cx="32" cy="32" r="23" stroke-dasharray="1 11.04" stroke-width="4"/>
              <path d="M32 0 36 4 32 8 28 4Z M32 56 36 60 32 64 28 60Z" fill="currentColor"/>
              <path d="M32 18V32L42 37" stroke-width="2.5"/>
              <path d="M32 37V9" transform={'rotate(' + ((elapsed ?? 0) % 60) * 6 + ' 32 32)'} stroke="var(--tt-jade)"/>
              <circle cx="32" cy="32" r="2" fill="currentColor"/>
            </svg>
            <div>
              <span role="timer" aria-label="Активное время">{duration(current ? elapsed : 0)}</span>
              <small>{current ? 'С ' + stamp(current.started_at) : 'Активное время'}</small>
            </div>
          </div>
          <div class="controls">
            {#if current}
              <button class="primary" disabled={saving} onclick={() => send(running ? 'pause' : 'resume', { id: current.id })}>
                {running ? 'Пауза' : 'Продолжить'}
              </button>
              <button disabled={saving || changed} onclick={() => send('finish', { id: current.id })}>Завершить</button>
            {:else}
              <button class="primary" disabled={saving} onclick={() => send('start')}>Начать сессию</button>
            {/if}
          </div>
        </div>
        <div class="totals">
          <div><small>Выручка</small>{@render money(current?.revenue)}</div>
          <div><small>Расходы</small>{@render money(current?.expenses)}</div>
          <div class:gain={current?.realized_profit > 0} class:loss={current?.realized_profit < 0}>
            <small>Реализованная прибыль</small>{@render money(current?.realized_profit)}
          </div>
          <div><small>Выручка в час</small>{@render money(rate)}</div>
        </div>
        <p class="basis">
          {#if current}<b>Обменов · {format(current.trades)} · Наград · {format(current.reward_count ?? 0)}</b>{/if}
          {#if current && current.realized_profit == null}
            Для расчёта прибыли не хватает данных.
          {:else}
            Учитываются подтверждённые обмены за активное время.
          {/if}
        </p>
        <form onsubmit={event => {
          event.preventDefault();
          if (current && changed && valid) void send('loot', { id: current.id, value: loot === '' ? null : Number(loot) });
        }}>
          <label for="session-loot">Оценка непроданной добычи</label>
          <div class="controls">
            <span class="input-wrap">
              <input id="session-loot" type="text" inputmode="numeric" placeholder={current?.loot_estimate == null ? 'Не указана' : format(current.loot_estimate)}
                disabled={!current || saving} value={loot} aria-invalid={!valid} oninput={event => draft = event.currentTarget.value}/>
              <img src="./wukong/ui/platinum.png" alt="пл."/>
            </span>
            <button type="submit" disabled={!changed || !valid || saving}>Сохранить</button>
            {#if changed}
              <button type="button" class="tt-action-link" disabled={saving} onclick={() => draft = null}>Отмена</button>
            {:else}
              <button type="button" class="tt-action-link" disabled={saving || current?.loot == null}
                onclick={() => send('loot', { id: current.id, value: null })}>Очистить</button>
            {/if}
          </div>
          <small class:loss={!valid}>
            {#if !valid}Введи целое число от 0 до 999 999 999.
            {:else if changed}Перед завершением сессии сохрани оценку или отмени изменение.
            {:else}Ручная оценка заменяет сумму из журнала. В выручку не входит.{/if}
          </small>
        </form>
      </section>

      <section class="session-calendar">
        {#if editing}
          <EventSettings settings={data.settings} {today} disabled={saving || today !== Math.floor(data.now / 86400)}
            oncancel={() => editing = false} onsave={settings => send('settings', { settings })}/>
        {:else}
          <header><h2>Календарь</h2><small>Местное время · {time.format(clockNow * 1000)}</small></header>
          {#each data.calendar as row (row.key)}
            {@const live = Number.isFinite(row.expiry) && row.expiry > clockNow}
            <div class="event" class:live class:baro={row.key==='baro'}>
              {#if row.key==='baro'}
                <svg class="void-mask" viewBox="0 0 36 40" aria-hidden="true">
                  <path fill="#10232a" d="M18 2 30 9 33 4 31 23 23 35 18 38 13 35 5 23 3 4 6 9Z"/>
                  <path fill="#947042" d="M6 9 18 2 30 9 22 14 18 10 14 14Z"/>
                  <path d="M4 13 14 19 18 32 22 19 32 13M7 22l6 4 2 9M29 22l-6 4-2 9"/>
                  <path fill="#87e3c5" d="m18 6 3 4-3 5-3-5Z"/>
                  <path stroke="#a8f3d9" stroke-width="2" d="m8 15 5 2m15-2-5 2"/>
                </svg>
              {/if}
              <div>
                <strong>{row.name}</strong>
                {#if live && row.subtitle}<small>{row.subtitle}</small>{/if}
              </div>
              <div>
                <small>{row.state}</small>
                {#if live}
                  <b>{duration(row.expiry - clockNow, true)}</b>
                  <small>{stamp(row.expiry)}</small>
                {:else if Number.isFinite(row.expiry)}
                  <small>Срок истёк</small>
                {/if}
              </div>
            </div>
          {/each}
          <div class="preferences">
            <button onclick={() => editing = true}>Уведомления и лимиты</button>
            <small>{data.calendar.some(row => data.settings[row.key]) ? 'Уведомления включены' : 'Уведомления выключены'}
              {#if data.settings.quiet_enabled}<br/>Тихие часы · {data.settings.quiet_start}–{data.settings.quiet_end}{/if}
            </small>
          </div>
        {/if}
      </section>
    </div>

    {#if gameSettings?.active || gameSettings?.history?.length}
      <section class="history">
        <header><h2>Миссии Warframe</h2><small>{gameSettings.active?'В миссии':'По данным EE.log'}</small></header>
        {#each gameSettings.history as m}
          <div class="event">
            <time>{stamp(m.observed)}</time>
            <span>{m.arbitration?'Арбитраж · ':''}{({MT_DEFENSE:'Оборона',MT_SURVIVAL:'Выживание',MT_EXTERMINATION:'Зачистка',MT_CAPTURE:'Захват',MT_RESCUE:'Спасение',MT_SPY:'Шпионаж',MT_EXCAVATE:'Раскопки',MT_INTEL:'Шпионаж',MT_MOBILE_DEFENSE:'Мобильная оборона',MT_INTERCEPTION:'Перехват'})[m.mode]||'Миссия'}</span>
            <span>{m.outcome}</span><strong>{duration(m.duration)}</strong>
          </div>
        {/each}
        <small>Длительность между отметками журнала. Изменения остатков без источника не включены в добычу миссии.</small>
      </section>
    {/if}
    <section class="history">
      <header><h2>История сессий</h2><small>Завершено · {format(data.history.length)}</small></header>
      {#if data.history.length}
        <table aria-label="Завершённые сессии, суммы в платине">
          <thead><tr>
            <th>Начало и конец</th><th>Активное время</th><th>Обмены</th><th>Выручка</th>
            <th>Расходы</th><th>Реализованная прибыль</th><th>Оценка добычи</th><th>Выручка, пл./ч</th>
          </tr></thead>
          <tbody>
            {#each data.history.slice(0, shown) as item (item.id)}
              <tr>
                <td>{stamp(item.started_at)}<small>{stamp(item.ended_at)}</small></td>
                <td>{duration(item.active_seconds)}</td><td>{format(item.trades)}</td><td>{format(item.revenue)}</td>
                <td>{format(item.expenses)}</td>
                <td class:gain={item.realized_profit > 0} class:loss={item.realized_profit < 0}>{format(item.realized_profit)}</td>
                <td>{format(item.loot ?? item.loot_estimate)}{#if item.reward_count}<small>Наград · {item.reward_count} ({item.reward_units} шт.)</small>{/if}</td><td>{format(item.per_hour)}</td>
              </tr>
            {/each}
          </tbody>
        </table>
        <div class="history-end">
          <small>Суммы в платине. Прочерк означает, что данных нет.</small>
          {#if shown < data.history.length}<button onclick={() => shown += 10}>Показать ещё</button>{/if}
        </div>
      {:else}
        <p>Здесь появятся итоги завершённых сессий.</p>
      {/if}
    </section>
  {/if}
</section>

<style>
  .sessions-screen {
    --rule: #a6a68850; --pad: clamp(13px, 1.35vw, 22px);
    container-type: inline-size; min-width: 0; color-scheme: dark; overflow-wrap: anywhere;
    font: 400 14px/1.35 var(--tt-ui); font-variant-numeric: tabular-nums;
  }
  .columns { display: grid; grid-template-columns: minmax(0, 1.08fr) minmax(0, 1fr); gap: var(--tt-gap); }
  .session, .session-calendar, .history {
    padding: var(--pad); min-width: 0; background: var(--tt-panel);
    box-shadow: var(--tt-panel-shadow); border-radius: 4px;
  }
  .session, .session-calendar { display: flex; flex-direction: column; }
  .session { background: var(--tt-major); }
  header, .chronometer, .clock, .controls, .event, .preferences, .history-end, .basis {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
  }
  header { border-bottom: 1px solid var(--rule); padding-bottom: 10px; }
  h2 { margin: 0; font: 400 clamp(18px, 1.55vw, 24px)/1.2 var(--tt-serif); }
  p { color: var(--tt-muted); margin: 12px 0 0; }
  small, .basis { font-size: 12px; color: var(--tt-muted); }
  small { display: block; }
  button, input {
    min-width: 0; font: 500 13px/1.3 var(--tt-ui); padding: 8px 14px; border-radius: 2px;
    color: var(--tt-gold); border: 1px solid #aa905f; background: #0c2027a6;
  }
  button:enabled:hover { background-color: var(--tt-select); filter: brightness(1.1); }
  .status { display: flex; align-items: center; gap: 8px; color: var(--tt-gold); font-size: 13px; }
  .status::before { content: ''; width: 7px; height: 7px; border: 1px solid currentColor; transform: rotate(45deg); }
  .status.running, .gain { color: var(--tt-jade); }
  .running::before { background: currentColor; box-shadow: 0 0 9px #88e0c369; }
  .failure, .loss { color: var(--tt-red); }
  .failure { margin: 0 0 12px; }
  .chronometer { padding: 12px 0; min-height: 100px; flex: 1; }
  .clock { justify-content: flex-start; gap: clamp(8px, 1.2cqw, 18px); }
  .clock svg { width: clamp(36px, 5cqw, 70px); color: var(--tt-gold); stroke: currentColor; fill: none; }
  .clock span { font-size: clamp(28px, 3.2cqw, 48px); line-height: 1.18; letter-spacing: .018em; }
  .chronometer .controls { justify-content: flex-end; flex-wrap: wrap; gap: 6px; }
  .chronometer .controls button { min-width: 100px; }
  .totals {
    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); flex: 1;
    background: linear-gradient(90deg, #0b1c2499, #0918208c);
    border-block: 1px solid var(--rule);
  }
  .totals div { min-width: 0; padding: 10px 15px; }
  .totals div:nth-child(even) { border-left: 1px solid var(--rule); }
  .totals div:nth-child(n+3) { border-top: 1px solid var(--rule); }
  .amount { display: block; margin-top: 2px; font-size: clamp(19px, 1.8cqw, 26px); }
  img { width: 18px; height: 18px; object-fit: contain; vertical-align: middle; margin-left: 6px; }
  .basis { margin: 9px 0 13px; }
  .basis b { white-space: nowrap; color: var(--tt-paper); font-weight: 500; }
  form { padding-top: 12px; border-top: 1px solid var(--rule); }
  form .controls { margin: 6px 0; }
  .input-wrap { min-width: 0; flex: 1; position: relative; }
  input { width: 100%; color: var(--tt-paper); background: var(--tt-well); border-color: #53656a; padding-right: 35px; }
  .input-wrap img { position: absolute; top: 50%; right: 9px; transform: translateY(-50%); pointer-events: none; }
  .event { padding: 8px 0; border-bottom: 1px solid var(--rule); flex: 1; }
  .event strong { font-weight: 500; display: block; margin-bottom: 4px; }
  .event div:last-child { flex: none; text-align: right; }
  .event b { font-size: 16px; font-weight: 500; color: var(--tt-gold); }
  .preferences { padding-top: 13px; }
  .preferences button { flex-shrink: 0; }
  .preferences small { text-align: right; }
  .history { margin-top: var(--tt-gap); }
  .history-end { margin-top: 10px; }
  table { width: 100%; table-layout: fixed; border-collapse: collapse; }
  th, td { padding: 9px 6px; text-align: right; border-bottom: 1px solid var(--rule); font: inherit; }
  th { position: static; background: none; white-space: normal; color: var(--tt-muted); font-size: 12px; letter-spacing: 0; }
  td { font-size: 13px; color: var(--tt-paper); }
  th:first-child, td:first-child { width: 17%; text-align: left; padding-left: 0; }
  th:nth-child(3) { width: 9%; }
  th:nth-child(6) { width: 14%; }
  @container (max-width: 1030px) {
    .sessions-screen .clock span { font-size: 28px; }
    .clock svg { width: 34px; }
    .chronometer { min-height: 85px; }
    .chronometer .controls button { min-width: 0; }
    .session button, .preferences button { padding: 8px 10px; font-size: 12px; }
    .totals div { padding: 8px 10px; }
    .event { padding: 6px 0; }
    th, td { padding: 8px 4px; }
    td { font-size: 12px; }
    .basis, small { font-size: 11.5px; }
  }
  @container (max-width: 804px) {
    .columns { grid-template-columns: minmax(0, 1fr); }
    .history { padding: 12px 8px; }
    th, td { font-size: 11px; }
  }
  @container (max-width: 620px) {
    .clock svg { display: none; }
    .chronometer, .preferences, .basis, form .controls { flex-wrap: wrap; }
    .input-wrap { min-width: 136px; }
    table, tbody, tr { display: block; }
    thead { display: none; }
    tr { display: grid; grid-template-columns: 1fr 1fr; column-gap: 12px; border-bottom: 1px solid var(--tt-bronze); }
    td, td:first-child { text-align: left; width: auto; padding: 6px 0; font-size: 13px; }
    td::before { display: block; font-size: 11px; color: var(--tt-muted); }
    td:nth-child(1)::before { content: 'Начало и конец'; }
    td:nth-child(2)::before { content: 'Активное время'; }
    td:nth-child(3)::before { content: 'Обмены'; }
    td:nth-child(4)::before { content: 'Выручка'; }
    td:nth-child(5)::before { content: 'Расходы'; }
    td:nth-child(6)::before { content: 'Реализованная прибыль'; }
    td:nth-child(7)::before { content: 'Оценка добычи'; }
    td:nth-child(8)::before { content: 'Выручка, пл./ч'; }
  }
</style>
