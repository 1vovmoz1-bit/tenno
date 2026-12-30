<script>
  import {onMount, untrack} from 'svelte';
  import {quoteIsFresh, variantText} from './market-terminal.mjs';
  import {chart, observe, readWatches, sides, watchKey, windows} from './market-history.mjs';

  let {call, account, itemId, variant, onitem, openWatch} = $props();
  const storageKey = untrack(() => 'tenno.market.watch.v1:' + account);
  const number = new Intl.NumberFormat('ru-RU', {maximumFractionDigits:2});
  const date = new Intl.DateTimeFormat('ru-RU', {day:'2-digit', month:'2-digit', hour:'2-digit', minute:'2-digit', timeZone:'UTC'});
  const fmt = n => Number.isFinite(n) ? number.format(n) : '—';
  const stamp = at => at > 0 ? date.format(at * 1000) : '—';
  let data = $state.raw(null), loading = $state(false), error = $state(''), notice = $state('');
  let period = $state('7d'), side = $state('ask'), threshold = $state(), now = $state(Date.now());
  let watches = $state.raw([]), storageError = $state(''), active = $state(false);
  let mounted = false;
  let key = $derived(watchKey(itemId, variant));
  let watch = $derived(watches.find(w => w.key === key));
  let live = $derived(data?.live), history = $derived(data?.history);
  let series = $derived(history?.windows[period]);
  let slots = $derived(chart(series, history?.as_of));
  // Use the plotted positions so the axis also follows a flat series and missing buckets.
  let priceTicks = $derived.by(() => {
    const points = slots.filter(slot => slot.point);
    if (!points.length) return [];
    const top = points.reduce((a,b) => a.y < b.y ? a : b);
    const bottom = points.reduce((a,b) => a.y > b.y ? a : b);
    const ticks = [{y:top.y, label:fmt(top.point.median)}];
    const low = fmt(bottom.point.median);
    if (top.y !== bottom.y && low !== ticks[0].label) {
      const mid = fmt((top.point.median + bottom.point.median) / 2);
      if (mid !== low && mid !== ticks[0].label) ticks.push({y:(top.y + bottom.y) / 2, label:mid});
      ticks.push({y:bottom.y, label:low});
    }
    return ticks;
  });
  let hourly = $derived(period === '48h');
  let fresh = $derived(!error && quoteIsFresh(live, now));
  let valid = $derived(Number.isFinite(threshold) && threshold > 0 && threshold <= 900000);
  let unchanged = $derived(side === watch?.side && threshold === watch?.threshold);
  let retryUntil = $state(0);
  const foreground = () => document.visibilityState === 'visible' && document.hasFocus();

  function save(list) {
    try {
      localStorage.setItem(storageKey, JSON.stringify(list));
      watches = list;
      return true;
    } catch {
      storageError = 'Не удалось сохранить список наблюдения на этом устройстве.';
      return false;
    }
  }

  function subscribe(event) {
    event.preventDefault();
    if (!valid || unchanged || !data?.complete || data.item.stale) return;
    const label = variantText(variant, data.item.subtype_labels);
    const entry = {key, item_id:itemId, variant:{...variant}, name:data.item.name, label, side, threshold,
      hit:false, after:Date.now()};
    if (save([entry, ...watches.filter(w => w.key !== key)])) notice = 'Порог сохранён. Ждём новую цену.';
  }

  async function load(force = false) {
    if (!itemId || loading || Date.now() < retryUntil) return;
    loading = true; notice = ''; error = '';
    try {
      const result = await call('market_history', {item_id:itemId, ...variant, force});
      if (!mounted || watchKey(result.item.item_id, result.variant) !== key) return;
      now = Date.now();
      data = result;
      retryUntil = now + (result.retry_after || 0) * 1000;
      onitem(result.item);
      if (!result.history?.windows[period]) period = windows.find(([id]) => result.history?.windows[id])?.[0] ?? '7d';
      const update = foreground() && !result.retry_after && observe(watch, result, now);
      if (update && save(watches.map(w => w.key === key ? update.watch : w)) && update.notify) {
        notice = 'Порог достигнут · ' + watch.name + ' · ' + sides[watch.side] + ' ' + fmt(watch.threshold) +
          ' пл. Сейчас ' + fmt(update.price) + ' пл. за шт.';
      }
    } catch (e) {
      if (mounted) error = String(e.message || e).slice(0, 250);
    } finally { loading = false; }
  }

  onMount(() => {
    mounted = true;
    try {
      watches = readWatches(localStorage, storageKey);
      if (watch) { side = watch.side; threshold = watch.threshold; }
    } catch { storageError = 'Список наблюдения недоступен на этом устройстве.'; }
    function sync() { active = foreground(); now = Date.now(); }
    sync();
    window.addEventListener('focus', sync);
    window.addEventListener('blur', sync);
    document.addEventListener('visibilitychange', sync);
    void load();
    return () => {
      mounted = false;
      window.removeEventListener('focus', sync);
      window.removeEventListener('blur', sync);
      document.removeEventListener('visibilitychange', sync);
    };
  });

  // One visible, selected watch only. No queue, background polling or automatic retries.
  $effect(() => {
    if (!active || loading) return;
    const deadlines = [retryUntil, ...[live, history].filter(Boolean).map(s => (s.checked + s.ttl) * 1000)];
    const next = Math.min(...deadlines.filter(t => t > now));
    if (watch && live && !live.stale && !data.retry_after && !storageError && !error && !fresh) {
      if (foreground() && live.checked * 1000 <= Date.now()) void load();
      return;
    }
    if (Number.isFinite(next)) {
      const timer = setTimeout(() => now = Date.now(), Math.max(20, next - Date.now() + 10));
      return () => clearTimeout(timer);
    }
  });
</script>

<div class="history">
  {#if !itemId}
    <div class="welcome"><h2>История рынка</h2><p>Выбери предмет в каталоге или открой сохранённое наблюдение.</p></div>
  {:else}
    <div class="line heading">
      <h3>Предложения онлайн</h3>
      <span>WFM v2 · {live ? (fresh ? 'проверено ' : 'устарело ') + stamp(live.checked) + ' UTC' : 'нет данных'}</span>
      <button onclick={() => load(true)} disabled={loading || now < retryUntil}>{loading ? 'Загрузка…' : '↻ Обновить цены'}</button>
    </div>
    {#if error}<p class="warning" role="status">{error}</p>{/if}
    {#if now < retryUntil}<p class="warning" role="status">Лимит WFM (429). Повтори после {stamp(retryUntil / 1000)} UTC. Уведомления приостановлены.</p>{/if}
    {#if data && !data.complete}
      <p class="warning">Выбери точный вариант выше, чтобы сравнить цены и настроить наблюдение.</p>
    {:else if data}
      <div class="quotes" class:dim={!fresh}>
        <div>Продавцы · от <b>{fmt(live?.ask)}</b> пл. / шт.</div>
        <div>Покупатели · до <b>{fmt(live?.bid)}</b> пл. / шт.</div>
      </div>
      <div class="line heading">
        <h3>Закрытые ордера</h3>
        <nav aria-label="Период истории">
          {#each windows as [id, label]}
            <button disabled={!history?.windows[id]} aria-pressed={!!series && period === id}
              onclick={() => period = id}>{label}</button>
          {/each}
        </nav>
      </div>
      <p>WFM v1 · {history ? (quoteIsFresh(history, now) && !error ? 'проверено ' : 'устарело ') + stamp(history.checked) + ' UTC' : 'источник недоступен'} · Закрытие ордера не подтверждает сделку.</p>
      {#if series}
        <div class="metrics">
          <div>Медиана¹<b>{fmt(series.median)} пл.</b></div>
          <div>Диапазон<b>{fmt(series.low)} – {fmt(series.high)}</b></div>
          <div>Объём<b>{fmt(series.volume)}</b></div>
          <div>Тренд<b class:up={series.trend > 0} class:down={series.trend < 0}>{series.trend > 0 ? '+' : ''}{fmt(series.trend)}{series.trend != null ? ' %' : ''}</b></div>
          <div>Ликвидность<b>{fmt(series.liquidity)} / {hourly ? 'ч' : 'дн.'}</b></div>
        </div>
        <div class="plot">
          <div class="line"><strong>Медианы, пл. · UTC</strong><span>Покрытие {series.coverage} из {series.expected} {hourly ? 'ч' : 'дн.'} · Последняя точка {stamp(series.last)} UTC</span></div>
          <div class="chart-grid">
            <div class="price-scale">
              {#each priceTicks as tick}
                <span style:top={tick.y / 84 * 100 + '%'}>{tick.label}</span>
              {/each}
            </div>
            <svg viewBox="0 0 700 84" role="img" aria-label="Медианы закрытых ордеров по времени, пропуски оставлены пустыми">
              {#each priceTicks as tick}
                <line x1="0" x2="700" y1={tick.y} y2={tick.y} stroke="#8ab6ae66" stroke-dasharray="4 4"/>
              {/each}
              {#each slots as slot, i}
                {@const prev = slots[i - 1]}
                {#if slot.point}
                  {#if prev?.point}<line x1={prev.x} y1={prev.y} x2={slot.x} y2={slot.y} stroke="currentColor" stroke-width="2"/>{/if}
                  <circle cx={slot.x} cy={slot.y} r={period === '90d' ? 2.4 : 4} fill="currentColor">
                    <title>{stamp(slot.at)} UTC · {fmt(slot.point.median)} пл. · Объём {fmt(slot.point.volume)}</title>
                  </circle>
                {:else}
                  <path d={'M' + (slot.x-2) + ' 42h4'} stroke="#71878a"/>
                {/if}
              {/each}
            </svg>
            <div class="time-scale">
              {#each [slots[0], slots[Math.floor(slots.length / 2)], slots.at(-1)] as slot}
                <span style:left={slot.x / 700 * 100 + '%'}>{stamp(slot.at)}</span>
              {/each}
            </div>
          </div>
        </div>
        <p>¹ Медиана {hourly ? 'часовых' : 'дневных'} медиан с учётом объёма. Тренд — от первой точки к последней. Ликвидность — средний объём за {hourly ? 'час' : 'день'} с данными.</p>
      {:else}
        <p class="warning">Нет сопоставимой истории. WFM может не публиковать данные для этого варианта.</p>
      {/if}
    {/if}
  {/if}

  <section class="watchlist" aria-label="Список наблюдения">
    <div class="line"><h3>Наблюдение · {watches.length}</h3>
      {#if data?.complete}
        <form onsubmit={subscribe}>
          <select aria-label="Условие порога" bind:value={side}>{#each Object.entries(sides) as [value, label]}<option {value}>{label}</option>{/each}</select>
          <input aria-label="Порог за штуку в платине" type="number" placeholder="Пл. / шт." min="0.01" max="900000" step="0.01" bind:value={threshold} required/>
          <button class="ux-gold-button" disabled={!valid || unchanged || data.item.stale || !!storageError}>{watch ? 'Изменить порог' : 'Наблюдать'}</button>
        </form>
      {/if}
    </div>
    <p>Проверяем только открытый предмет в активном окне. При достижении порога уведомим здесь один раз до выхода цены за порог.</p>
    {#if storageError}<p class="warning">{storageError}</p>{/if}
    {#if notice}<p class="notice" role="status">{notice}</p>{/if}
    {#each watches as row (row.key)}
      <div class="entry" class:chosen={row.key === key}>
        <button onclick={() => { if (row.key !== key) openWatch(row); }}>{row.name} {row.label || ''} <strong>{sides[row.side]} {fmt(row.threshold)} пл.</strong></button>
        <button class="remove-watch" aria-label={'Удалить наблюдение ' + row.name} onclick={() => { save(watches.filter(w => w.key !== row.key)); notice = ''; }}>Удалить</button>
      </div>
    {/each}
  </section>
</div>

<style>
  .history {padding:0 16px 14px; color:var(--tt-muted); font:12px/1.45 var(--tt-ui); font-variant-numeric:tabular-nums}
  h2,h3,p {margin:0;letter-spacing:normal;text-transform:none}
  h2,h3 {font:400 21px/1.2 var(--tt-serif);color:var(--tt-paper)}
  .welcome {padding:36px 0 20px;text-align:center;background:url('/wukong/archive/diadem.svg') top center/135px auto no-repeat}
  .line,form,nav,.entry {display:flex;align-items:center;gap:6px;flex-wrap:wrap}
  .line {justify-content:space-between;gap:6px 12px}
  .heading {margin:12px 0 6px}
  .heading>span {margin-right:auto}
  button,input,select {min-width:0;min-height:30px;padding:4px 9px;border-radius:2px;border:1px solid #53656a;background:#13272e;color:var(--tt-paper);font:600 12px var(--tt-ui);box-shadow:none}
  button {background:#1f343b}
  input {width:100px}
  button:disabled {opacity:.48;cursor:default}
  button:enabled:hover,button[aria-pressed=true],form button {color:var(--tt-gold);border-color:var(--tt-bronze);background:var(--tt-select)}
  .quotes,.metrics {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));border:1px solid #485e61;background:#0f232a}
  .quotes>div,.metrics>div {padding:7px 12px;border-left:1px solid #395155}
  .quotes>div:first-child {border-left:2px solid var(--tt-jade)}
  .quotes>div:last-child {border-left:2px solid var(--tt-sky)}
  b {color:var(--tt-paper);font:600 18px var(--tt-ui)}
  .quotes b {color:var(--tt-jade);margin:0 5px}
  .quotes>div:last-child b {color:var(--tt-sky)}
  .dim {opacity:.65}
  .metrics {grid-template-columns:repeat(auto-fit,minmax(108px,1fr));margin-top:9px}
  .metrics b {display:block;margin-top:3px;overflow-wrap:anywhere}
  .plot {padding:9px 12px;margin:0 0 6px;background:#0c1e26;border:1px solid #40565b;border-top:0;font-size:11px}
  .chart-grid {display:grid;grid-template-columns:max-content minmax(0,1fr);column-gap:9px;margin:6px 0 0;color:#ccdad5}
  .price-scale {display:grid;grid-template-areas:"scale";text-align:right}
  .price-scale span {grid-area:scale;position:relative;align-self:start;transform:translateY(-50%)}
  svg {display:block;width:100%;height:auto;color:var(--tt-gold)}
  .time-scale {grid-column:2;position:relative;min-height:1.5em}
  .time-scale span {position:absolute;white-space:nowrap;transform:translateX(-50%)}
  .time-scale span:first-child {transform:none}
  .time-scale span:last-child {transform:translateX(-100%)}
  @media(max-width:640px) {.time-scale span:nth-child(2) {display:none}}
  circle:hover {fill:var(--tt-paper)}
  section {border-top:1px solid #83775c;padding-top:12px;margin-top:13px}
  section p,.welcome p,.warning {margin-top:7px}
  .entry {margin-top:6px;border-bottom:1px solid #395155;padding:4px}
  .entry button {background:none;border-color:transparent}
  .entry button:first-child {flex:1;text-align:left;overflow-wrap:anywhere}
  .chosen {background:var(--tt-select)}
  strong {color:var(--tt-gold);font-weight:600}
  .entry strong {margin-left:10px}
  .up,.notice {color:var(--tt-jade)}
  .down,.warning {color:#f5bc95}
  .notice {background:#12352f;border-left:2px solid;padding:7px 10px}
</style>
