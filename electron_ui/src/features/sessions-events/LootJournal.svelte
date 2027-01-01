<script>
  import { onMount } from 'svelte';
  import RelicNotes from './RelicNotes.svelte';
  import StockChanges from './StockChanges.svelte';
  import { call } from '../planning-bridge.mjs';

  let { clockNow, onSessions } = $props();
  const number = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 });
  const date = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' });
  const day = new Intl.DateTimeFormat('ru-RU', { day: '2-digit', month: '2-digit' });
  const hour = new Intl.DateTimeFormat('ru-RU', { timeStyle: 'short' });
  const fmt = n => Number.isFinite(n) ? number.format(n) : '—';
  const stamp = t => Number.isFinite(t) ? date.format(1000 * t) : '—';
  const fraction = s => s?.known ? fmt(s.rare * 100 / s.known) + '%' : '—';
  const rarities = { common: 'Обычная', uncommon: 'Необычная', rare: 'Редкая' };
  const refinements = { Intact: 'Нетронутая', Exceptional: 'Исключительная', Flawless: 'Безупречная', Radiant: 'Сияющая' };
  const fissures = 'Разрывы Бездны';

  let data = $state.raw(null), busy = $state(''), failure = $state('');
  let sessionId = $state(''), eventId = $state(''), page = $state.raw(null);
  let manualGrade = $state('');
  let manual = $state(false), item = $state(''), quantity = $state(1), method = $state(fissures);
  let matches = $state.raw([]), searchFailed = $state(false);
  let selected = $state(null), own = $state(null), refinement = $state(''), grades = $state([]);
  let generation = 0, queued = false, manualId = '';
  const sessions = $derived([data?.current, ...(data?.history ?? [])].filter(Boolean));
  const session = $derived(sessions.find(s => s.id === sessionId) ?? sessions[0]);
  const running = $derived(session?.status === 'running');
  const stats = $derived(session?.stats);
  const luck = $derived(data?.luck);
  const pending = $derived(page?.pending ?? []);
  const scan = $derived(pending.find(row => row.event_id === eventId) ?? pending[0]);
  const saving = $derived(!!busy);
  const active = $derived(data?.current);
  const elapsed = $derived(active?.status === 'running' ? active.active_seconds + Math.max(0, clockNow - data.now) : 0);
  const rate = $derived(running && elapsed > 0 && stats?.potential != null
    ? stats.potential * 3600 / elapsed : stats?.per_hour);
  const currentRate = $derived(elapsed > 0 && active.stats.confirmed_revenue != null
    ? active.stats.confirmed_revenue * 3600 / elapsed : active?.stats.actual_per_hour);
  const realizedRate = $derived(running ? currentRate : stats?.actual_per_hour);
  const bestFinished = $derived(Math.max(0, ...(data?.history ?? []).map(s => s.stats.actual_per_hour ?? 0)));
  const bestRate = $derived(Math.max(bestFinished, currentRate ?? 0));
  const efficiency = $derived(bestRate && realizedRate != null ? realizedRate / bestRate * 100 : null);
  const trend = $derived(sessions.filter(s => s.stats?.count).slice(0, 8).reverse());
  const peak = $derived(Math.max(1, ...trend.flatMap(s => [s.stats.potential ?? 0, s.stats.confirmed_revenue ?? 0])));
  const methods = $derived([...new Set([fissures, ...(data?.methods ?? []).map(m => m.method)])]);
  const valid = $derived(method.trim() && (manual
    ? running && item.trim() && Number.isInteger(quantity) && quantity >= 1 && quantity <= 9999
    : !!scan?.slots[selected]?.name));

  function chooseScan(id) {
    eventId = id;
    selected = own = null;
    refinement = '';
    grades = scan?.slots.map(slot => slot.rarity ?? '') ?? [];
  }

  function toggleManual(open) {
    manual = open;
    manualGrade = '';
    item = '';
    quantity = 1;
    manualId = open ? crypto.randomUUID() : '';
    method = open ? '' : fissures;
  }

  const pageSize = 10;
  const lastPage = count => Math.floor(Math.max(0, count - 1) / pageSize) * pageSize;

  function chooseSession(id) {
    if (saving || session?.id === id) return;
    sessionId = id;
    toggleManual(false);
    page = null;
    chooseScan('');
    void send('journal_page');
  }

  async function send(action, fields = {}) {
    if (!window.tenno?.call) { failure = 'Журнал доступен в приложении Tenno Trade.'; return; }
    if (busy && action === 'journal') { queued = true; return; }
    if (saving) return;
    const token = ++generation;
    let committed = false;
    busy = action;
    failure = '';
    try {
      if (action !== 'journal_page') {
        const next = await call('sessions_events', { action, ...fields });
        if (token !== generation) return;
        committed = action !== 'journal';
        const previous = session?.id;
        data = next;
        if (previous !== session?.id) {
          page = null;
          sessionId = session?.id ?? '';
          chooseScan('');
          toggleManual(false);
        } else if (action === 'manual' || !running && manual) toggleManual(false);
      }
      if (!session) return;
      const offset = ['manual', 'confirm'].includes(action) ? 0 : fields.offset ?? page?.offset ?? 0;
      const pendingOffset = fields.pending_offset ?? page?.pending_offset ?? 0;
      const nextPage = await call('sessions_events', {
        action: 'journal_page', id: session.id,
        offset: Math.min(offset, lastPage(session.reward_count)),
        pending_offset: Math.min(pendingOffset, lastPage(session.pending_count))
      });
      if (token !== generation) return;
      page = nextPage;
      if (scan?.event_id !== eventId) chooseScan(scan?.event_id ?? '');
    } catch (error) {
      if (token !== generation) return;
      if (committed) {
        page = null;
        failure = 'Изменения сохранены. Не удалось обновить список наград.';
      } else failure = error?.message || 'Не удалось открыть журнал.';
    } finally {
      if (token === generation) {
        busy = '';
        if (queued) { queued = false; void send('journal'); }
      }
    }
  }

  function save() {
    if (!valid || saving) return;
    const common = { id: session.id, method: method.trim() };
    if (manual) {
      void send('manual', { ...common, event_id: manualId, item: item.trim(), quantity, rarity: manualGrade || null });
    } else {
      void send('confirm', { ...common, event_id: scan.event_id, own, selected,
        refinement: own == null ? null : refinement || null,
        rarity: grades[own] || null, selected_rarity: grades[selected] || null });
    }
  }

  onMount(() => {
    void send('journal');
    const off = window.tenno?.onBackend?.(event => {
      if (['sessions_changed', 'game_trade'].includes(event.event)) void send('journal');
    });
    return () => { generation++; off?.(); };
  });

  $effect(() => {
    const query = item.trim();
    matches = [];
    searchFailed = false;
    if (!manual || query.length < 2) return;
    let active = true;
    const timer = setTimeout(async () => {
      try {
        const rows = await call('sessions_events', { action: 'loot_search', query });
        if (active) matches = rows;
      } catch {
        if (active) searchFailed = true;
      }
    }, 250);
    return () => { active = false; clearTimeout(timer); };
  });
</script>

{#snippet money(value, signed = false)}
  <span class="money">{signed && value > 0 ? '+' : ''}{fmt(value)}{#if Number.isFinite(value)}<img src="./wukong/ui/platinum.png" alt="пл." />{/if}</span>
{/snippet}

{#snippet grade(index, label)}
  <label>{label}
    <select bind:value={grades[index]}>
      <option value="">Неизвестна</option>
      {#each Object.entries(rarities) as [key, name]}<option value={key}>{name}</option>{/each}
    </select>
  </label>
{/snippet}

{#snippet pager(offset, count, field, label)}
  {#if count > pageSize}
    <nav aria-label={label}>
      <button type="button" disabled={saving || !offset} onclick={() => send('journal_page', { [field]: offset - pageSize })}>Назад</button>
      <small>{offset + 1}–{Math.min(offset + pageSize, count)} из {count}</small>
      <button type="button" disabled={saving || offset + pageSize >= count} onclick={() => send('journal_page', { [field]: offset + pageSize })}>Далее</button>
    </nav>
  {/if}
{/snippet}

<section class="journal" aria-label="Журнал добычи">
  {#if failure}
    <p role="alert">{failure} <button onclick={() => send('journal')}>Обновить</button></p>
  {/if}
  {#if !data}
    {#if !failure}<p role="status">Загружаю журнал…</p>{/if}
  {:else}
    <div class="mast panel">
      <header>
        <h2>Журнал добычи</h2>
        {#if session}
          <select aria-label="Сессия" disabled={saving} value={session.id} onchange={e => chooseSession(e.currentTarget.value)}>
            {#each sessions as row (row.id)}
              <option value={row.id}>{row.status === 'running' ? 'Активна · ' : row.status === 'paused' ? 'На паузе · ' : ''}{stamp(row.started_at)}{row.pending_count ? ' · OCR ' + row.pending_count : ''}</option>
            {/each}
          </select>
        {/if}
        {#if running}
          <button disabled={saving} onclick={() => toggleManual(!manual)}>{manual ? 'К наградам OCR' : '＋ Вручную'}</button>
        {:else}
          <button class="gold" disabled={saving} onclick={onSessions}>{data.current ? 'К сессии' : 'Начать сессию'}</button>
        {/if}
      </header>
      {#if stats}
        <div class="metrics">
          <div><small>Непроданная добыча</small><strong>{@render money(stats.unsold)}</strong>
            <small>{#if stats.unpriced}Без цены · {stats.unpriced} / {stats.count} · оценено {@render money(stats.priced_total)}{:else}По оценке · {stats.count - stats.confirmed_sold} шт.{/if}</small>
          </div>
          <div><small>Выручка от добычи</small><strong class="jade">{@render money(stats.confirmed_revenue)}</strong><small>Подтверждено · {stats.confirmed_sold} шт.</small></div>
          <div><small>Оценка добычи в час</small><strong>{@render money(rate)}</strong><small>Все находки за активный час</small></div>
          <div><small>Выгода от выбора</small><strong class:jade={stats.ally_gain > 0} class:loss={stats.ally_gain < 0}>{@render money(stats.ally_gain, true)}</strong><small>Союзник минус своя · {stats.ally_count} сравн.</small></div>
        </div>
      {/if}
    </div>

    <RelicNotes />
    <StockChanges />

    {#if !session}
      <section class="panel empty"><h3>Первая запись</h3><p>Начните сессию. После открытия реликвии подтвердите выбранную награду или добавьте добычу вручную.</p></section>
    {:else}
      <div class="columns">
        <div class="stack">
          <section class="panel">
            {#if manual || scan}
              <form onsubmit={e => { e.preventDefault(); save(); }}>
                <fieldset disabled={saving}>
                  {#if manual}
                    <h3>Добавить добычу</h3>
                    <div class="row">
                      <label class="wide">Предмет
                        <input list="loot-items" bind:value={item} placeholder="Название из каталога" maxlength="160" required />
                        <datalist id="loot-items">{#each matches as match}<option value={match.name}></option>{/each}</datalist>
                      </label>
                      <label>Штук<input type="number" min="1" max="9999" step="1" bind:value={quantity} required /></label>
                    </div>
                    <label>Редкость
                      <select bind:value={manualGrade}>
                        <option value="">Неизвестна</option>
                        {#each Object.entries(rarities) as [key, name]}<option value={key}>{name}</option>{/each}
                      </select>
                    </label>
                    <small>{searchFailed ? 'Поиск недоступен. ' : ''}Если названия нет в каталоге, запись останется без цены.</small>
                  {:else}
                    <header>
                      <h3>Награды OCR · {page.pending_count}</h3>
                      {#if pending.length > 1}
                        <select aria-label="Экран наград" value={scan.event_id} onchange={e => chooseScan(e.currentTarget.value)}>
                          {#each pending as row, i}<option value={row.event_id}>{page.pending_offset + i + 1} · {stamp(row.at)}</option>{/each}
                        </select>
                      {:else}<small>{stamp(scan.at)}</small>{/if}
                    </header>
                    <div class="slots">
                      {#each scan.slots as slot, i}
                        <div class:chosen={selected === i}>
                          <b>{slot.name || 'Не распознано'}</b>
                          {@render money(slot.price)}
                          <button type="button" disabled={!slot.name} aria-pressed={own === i} aria-label={'Моя реликвия · ' + (slot.name || i+1)}
                            onclick={() => own = own === i ? null : i}>Моя</button>
                          <button type="button" disabled={!slot.name} aria-pressed={selected === i} aria-label={'Забрал · ' + (slot.name || i+1)}
                            onclick={() => selected = i}>Забрал</button>
                        </div>
                      {/each}
                    </div>
                    {#if own != null || selected != null}
                      <div class="row">
                        {#if own != null}
                          {@render grade(own, 'Редкость моей')}
                          <label>Улучшение
                            <select bind:value={refinement}>
                              <option value="">Без данных</option>
                              {#each Object.entries(refinements) as [key, name]}<option value={key}>{name}</option>{/each}
                            </select>
                          </label>
                        {/if}
                        {#if selected != null && selected !== own}{@render grade(selected, 'Редкость взятой')}{/if}
                      </div>
                      {#if own != null}<small>Улучшение указывайте только для стандартных реликвий. Для Этерны оставьте «Без данных».</small>{/if}
                    {:else}<small>Отметьте, что забрали. Для расчёта удачи укажите свою награду и улучшение реликвии.</small>{/if}
                  {/if}
                  <div class="row actions">
                    <label class="wide">Способ фарма
                      <input bind:value={method} list="loot-methods" maxlength="48" placeholder="Например, выживание" required />
                      <datalist id="loot-methods">{#each methods as name}<option value={name}></option>{/each}</datalist>
                    </label>
                    {#if !manual}
                      <button type="button" onclick={() => send('dismiss', { id: session.id, event_id: scan.event_id })}>Пропустить</button>
                    {/if}
                    <button class="gold" disabled={!valid}>Подтвердить</button>
                  </div>
                </fieldset>
              </form>
              {#if !manual && page}{@render pager(page.pending_offset, page.pending_count, 'pending_offset', 'Экраны наград')}{/if}
            {:else if !page}<small>{failure ? 'Награды недоступны' : 'Загружаю награды…'}</small>
            {:else}
              <h3>Награды OCR</h3>
              <p>{running ? 'Новые награды появятся после распознавания. В журнал попадёт только подтверждённая добыча.' : 'Нет наград для подтверждения.'}</p>
            {/if}
          </section>
          <section class="panel">
            <header><h3>Получено · {stats?.count ?? 0} шт.</h3><small>Оценка всех находок {@render money(stats?.potential)}</small></header>
            {#each (page?.rewards ?? []) as reward (reward.event_id)}
              {@const slot = reward.slots[reward.selected]}
              <div class="entry">
                <div><b>{slot.name} × {reward.quantity}</b>
                  <small>{stamp(reward.at)} · {reward.method} · {rarities[slot.rarity] ?? 'Редкость неизвестна'}{reward.own != null ? reward.own === reward.selected ? ' · Моя' : ' · Союзник' : ''}</small>
                </div>
                <div>{@render money(slot.price == null ? null : slot.price * reward.quantity)}
                  {#if reward.confirmed_sold}<small class="jade">Продано {reward.confirmed_sold} шт. · {@render money(reward.confirmed_revenue)}</small>{/if}
                  {#if reward.origin === 'stock'}<small>Последняя привязка: старые запасы</small>{/if}
                </div>
              </div>
              {#each (reward.pending_sales ?? []) as sale (sale.sale_id)}
                <div class="match">
                  <small>{sale.legacy ? 'Старая группа продаж: точные сделки не сохранены' : sale.when || 'Возможная продажа'} · {sale.quantity} шт. за {@render money(sale.payout)}. Откуда предмет?</small>
                  <form class="row" onsubmit={e => {
                    e.preventDefault();
                    const qty = sale.legacy || sale.quantity === 1 ? sale.quantity : Number(new FormData(e.currentTarget).get('quantity'));
                    if (Number.isInteger(qty) && qty >= 1 && qty <= sale.quantity) void send('attribute', {
                      id: session.id, event_id: reward.event_id, revision: reward.revision,
                      sale_id: sale.sale_id, origin: 'loot', quantity: qty
                    });
                  }}>
                    {#if sale.quantity > 1 && !sale.legacy}
                      <label>Штук из добычи<input name="quantity" type="number" min="1" max={sale.quantity} step="1" value={sale.quantity} required disabled={saving}/></label>
                    {/if}
                    <button type="submit" disabled={saving}>Из добычи</button>
                    <button type="button" disabled={saving} onclick={() => send('attribute', {
                      id: session.id, event_id: reward.event_id, revision: reward.revision,
                      sale_id: sale.sale_id, origin: 'stock', quantity: 0
                    })}>Из старых запасов</button>
                  </form>
                  {#if sale.quantity > 1 && !sale.legacy}<small>Остальные экземпляры будут учтены как старые запасы.</small>{/if}
                  {#if sale.legacy}<small>Подтверждай только если вся группа одного происхождения.</small>{/if}
                </div>
              {/each}
              {#if reward.pending_sale_count > reward.pending_sales?.length}
                <small>Ещё {reward.pending_sale_count - reward.pending_sales.length} продаж после разбора этих.</small>
              {/if}
            {:else}{#if page}<p>Подтверждённых записей пока нет.</p>{/if}{/each}
            <small>Оценка по ценам на момент открытия или подтверждения. В выручку входят только подтверждённые продажи добычи.</small>
            {#if page}{@render pager(page.offset, page.reward_count, 'offset', 'Полученная добыча')}{/if}
          </section>
          {#if data.earnings?.length}
            <section class="panel">
              <header><h3>Лидеры продаж</h3><small>Все сессии</small></header>
              {#each data.earnings as row}
                <div class="entry"><b>{row.name} × {row.sold}</b><span class="jade">{@render money(row.revenue)}</span></div>
              {/each}
              <small>Только подтверждённые продажи добычи.</small>
            </section>
          {/if}
        </div>
        <div class="stack">
          <section class="panel">
            <h3>Лучшая добыча</h3>
            <div class="best">
              {#each (stats?.best ?? []).slice(0, 3) as slot, i}
                <div><span class="rank">{i + 1}</span><b>{slot.name}</b>{@render money(slot.price)}</div>
              {:else}<p>Нужны награды с известной ценой.</p>{/each}
            </div>
            <div class="entry"><b>Доля редких наград</b><span>{fraction(stats)} · {stats?.rare ?? 0} из {stats?.known ?? 0}</span></div>
            <div class="entry"><b>Личная удача</b><span class="jade">{luck?.ratio == null ? (luck?.sample ?? 0) + ' / 20' : '× ' + fmt(luck.ratio)}</span></div>
            <small>Свои реликвии за все сессии · {fmt(luck?.sample)} с известной редкостью и улучшением. Редких · {fmt(luck?.rare)}, ожидалось · {fmt(luck?.expected)}. Коэффициент от 20 открытий.</small>
          </section>
          <section class="panel">
            <header><h3>Выручка от добычи в час</h3><span class="jade">{efficiency == null ? '—' : fmt(efficiency) + '%'}</span></header>
            <div class="meter" aria-hidden="true"><i style:width={(efficiency ?? 0) + '%'}></i></div>
            <small>Подтверждено · {@render money(realizedRate)} из {@render money(bestRate || null)} в лучшей сессии</small>
            <h3 class="trend">Доход от добычи по сессиям</h3>
            {#if trend.length}
              <small class="legend">Потенциал <span class="jade">Подтверждённая выручка</span> · пл.</small>
              <div class="chart">
                {#each trend as row}
                  {@const s = row.stats}
                  <button class:active={session.id === row.id} disabled={saving} onclick={() => chooseSession(row.id)}
                    title={stamp(row.started_at) + ' · Потенциал ' + fmt(s.potential) + ' · Выручка ' + fmt(s.confirmed_revenue)}>
                    <small>{day.format(row.started_at * 1000)}<br/>{hour.format(row.started_at * 1000)}</small>
                    <span>{fmt(s.potential)}</span>
                    <span class="bars"><i style:height={(s.potential ?? 0) / peak * 100 + '%'}></i><i style:height={s.confirmed_revenue / peak * 100 + '%'}></i></span>
                    <span class="jade">{fmt(s.confirmed_revenue)}</span>
                  </button>
                {/each}
              </div>
            {:else}<p>Здесь появятся последние восемь сессий с добычей.</p>{/if}
          </section>
          <section class="panel">
            <header><h3>Способы фарма</h3><small>Все сессии</small></header>
            {#if data.methods?.length}
              <table>
                <thead><tr><th>Способ</th><th>Шт.</th><th>Редкие</th><th>Оценка</th><th>Выручка</th><th>Пл./ч</th></tr></thead>
                <tbody>
                  {#each data.methods as m}
                    <tr><td>{m.method}</td><td>{m.count}</td><td>{fraction(m)}</td><td>{fmt(m.potential)}</td><td class="jade">{fmt(m.confirmed_revenue ?? m.revenue)}</td><td class="jade">{fmt(m.actual_per_hour)}</td></tr>
                  {/each}
                </tbody>
              </table>
              <small>Только подтверждённые продажи. Выручка в час рассчитывается для сессий с одним способом фарма.</small>
            {:else}<p>Укажите способ при подтверждении добычи.</p>{/if}
          </section>
        </div>
      </div>
    {/if}
  {/if}
</section>

<style>
  .journal {
    --line: #b6a37752; --pad: clamp(12px, 1.15vw, 19px);
    container-type: inline-size; min-width: 0; color-scheme: dark; overflow-wrap: anywhere;
    font: 400 14px/1.35 var(--tt-ui); font-variant-numeric: tabular-nums;
  }
  .columns, .stack, fieldset { display: grid; gap: var(--tt-gap); min-width: 0; align-content: start; }
  .columns { grid-template-columns: minmax(0, 1.24fr) minmax(0, 1fr); margin-top: var(--tt-gap); }
  .panel {
    background: var(--tt-panel); padding: var(--pad); border: 1px solid #97835d; border-radius: 4px;
    box-shadow: inset 0 1px #ffe2a34a, inset 0 0 0 3px #07151b88, inset 0 0 0 4px #caa56825, 0 4px 10px #0005;
  }
  .mast { background: var(--tt-major); }
  .empty { margin-top: var(--tt-gap); }
  header, .entry, .row, nav { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  h2, h3 { font: 400 clamp(18px, 1.8cqw, 24px)/1.2 var(--tt-serif); margin: 0; color: var(--tt-heading); }
  h2 { font-size: clamp(22px, 2.2cqw, 30px); margin-right: auto; }
  p { color: var(--tt-muted); margin: 8px 0 0; }
  small, label, th { font-size: 12px; color: var(--tt-muted); font-weight: 400; }
  small { display: block; }
  b { font-weight: 550; }
  .jade { color: var(--tt-jade); }
  .loss, [role=alert] { color: var(--tt-red); }
  [role=alert] { margin: 0 0 10px; }
  .metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); margin-top: 10px;
    border-block: 1px solid var(--line); background: linear-gradient(90deg, #0b1c2499, #0918208c); }
  .metrics > div { padding: 8px 1.2cqw; }
  .metrics > div + div { border-left: 1px solid var(--line); }
  strong { display: block; font-size: clamp(21px, 2.2cqw, 32px); font-weight: 500; color: var(--tt-gold); }
  .money img { width: 1em; height: 1em; object-fit: contain; margin-left: .3em; vertical-align: -.12em; }
  button, input, select {
    min-width: 0; font: 500 13px/1.25 var(--tt-ui); padding: 7px 9px; border-radius: 2px;
    color: var(--tt-gold); border: 1px solid #aa905f; background: #0c2027a6;
  }
  button:enabled:hover { background-color: var(--tt-select); filter: brightness(1.13); }
  button:disabled { opacity: .52; }
  button[aria-pressed=true] { border-color: var(--tt-jade); background: #1c554c; color: #b3ffe9; }
  button.gold { background: linear-gradient(#fce2a7,#c99d5f); color: #14242a; border-color: #ffe4ab; font-weight: 700; }
  input, select { color: var(--tt-paper); background: var(--tt-well); border-color: #53656a; }
  fieldset { gap: 10px; border: 0; margin: 0; padding: 0; grid-template-columns: minmax(0, 1fr); }
  .row { align-items: end; }
  label { flex: 1; min-width: 0; }
  label.wide { flex: 3; }
  label input, label select { display: block; width: 100%; margin-top: 4px; }
  .actions { padding-top: 9px; border-top: 1px solid var(--line); }
  .slots, .best { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 6px; }
  .slots > div, .best > div {
    display: grid; grid-template-rows: 1fr auto auto auto; align-items: center; gap: 5px;
    text-align: center; border: 1px solid #667574; padding: 8px 6px;
    background: radial-gradient(ellipse at 50% 0%, #42675f66, transparent 80%), #071a21b3;
  }
  .slots > .chosen { border-color: var(--tt-jade); box-shadow: inset 0 2px var(--tt-jade); }
  .slots b, .best b { font-size: 13px; }
  .slots .money, .best .money { color: var(--tt-gold); font-size: 16px; }
  .slots button { padding: 5px 2px; font-size: 12px; }
  .slots button:first-of-type:not([aria-pressed=true]) { color: var(--tt-muted); border-color: #53656a; }
  .entry { padding: 9px 0; border-top: 1px solid var(--line); margin-top: 6px; font-size: 13px; }
  .entry > :last-child { text-align: right; }
  .best { margin: 10px 0; }
  .best > div { grid-template-rows: auto 1fr auto; border-color: #827456; }
  .best > div:first-child {
    background: radial-gradient(ellipse at 50% 0%, #b7924a50, transparent 75%), #101e21;
    border-color: #cfad70;
  }
  .rank {
    width: 48px; margin: auto; line-height: 27px; color: var(--tt-gold);
    background: url('/wukong/archive/aureole.svg') center/contain no-repeat;
  }
  .meter { height: 7px; background: var(--tt-well); margin: 10px 0 6px; border: 1px solid var(--line); }
  .meter i { display: block; height: 100%; background: linear-gradient(90deg, #31796f, var(--tt-jade)); }
  .trend { margin-top: 15px; }
  .legend { color: var(--tt-gold); margin-block: 8px; }
  .legend span { margin-left: 10px; }
  .chart { display: flex; gap: 2px; }
  .chart button {
    display: grid; flex: 1; padding: 3px 0; gap: 4px; font-size: 12px;
    background: #09192088; border: 1px solid transparent;
  }
  .chart .active { border-color: #caa568aa; }
  .bars { height: clamp(38px, 6vh, 68px); display: flex; align-items: end; justify-content: center; gap: 2px; border-bottom: 1px solid var(--line); }
  .bars i { width: min(28%, 14px); background: linear-gradient(#f7d994, #ad7d44); }
  .bars i + i { background: linear-gradient(#9beecf, #41847b); }
  .chart small { font-size: 11px; }
  nav { margin-top: 10px; }
  .match { background: #101f27aa; padding: 8px; border-left: 2px solid var(--tt-gold); margin-bottom: 10px; }
  .match .row { justify-content: start; flex-wrap: wrap; margin-top: 6px; }
  table { width: 100%; border-collapse: collapse; margin-block: 8px; }
  td, th { text-align: right; padding: 6px 3px; border-bottom: 1px solid var(--line); }
  td { font-size: 13px; }
  td:first-child, th:first-child { text-align: left; }
  @container (max-width: 900px) {
    .columns { grid-template-columns: minmax(0, 1.21fr) minmax(0, 1fr); }
    .slots b, .best b, .entry { font-size: 12px; }
    .slots > div { padding: 6px 4px; }
    .row { gap: 5px; }
    button, select, input { padding: 7px 5px; font-size: 12px; }
    .chart button { font-size: 11px; }
  }
  @container (max-width: 750px) {
    .columns { grid-template-columns: minmax(0, 1fr); }
    .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    header, .row { flex-wrap: wrap; }
  }
</style>
