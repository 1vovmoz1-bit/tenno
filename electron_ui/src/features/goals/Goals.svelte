<script module>
  let lastGoal='money'; // keep the selected goal when returning from its destination
</script>
<script>
  import {onMount} from 'svelte';
  import {warmPlanningCatalog} from '../planning-bridge.mjs';
  import {loadGoals} from './controller.mjs';

  import {buildLink,canOpen,nextStep} from './handoff.mjs';
  let {onopen}=$props();
  const evidence={
    money:'Подтверждённые обмены после старта. Объявление или шёпот не меняет счёт.',
    wisp:'Учитываются свободные остатки после ордеров и резервов.',
    mastery:'Опыт профиля или ручная отметка. Владение не подтверждает мастерство.',
    build:'Наличие снаряжения и модов нужного ранга. Цена мода не считается прогрессом.'
  };
  const marks = {
    sell: 'M4 17 18 3 M8 3h10v10 M4 21h16',
    buy: 'M18 3 4 17 M4 7v10h10 M4 21h16',
    farm: 'M12 22C9 18 4 14 4 9a8 8 0 0 1 16 0c0 5-5 9-8 13Z M9 9l3-3 3 3-3 3Z',
    craft: 'M3 8l9-5 9 5-9 5Z M3 12l9 5 9-5 M3 16l9 5 9-5',
    relic: 'M12 2C7 3 4 9 4 13a8 8 0 0 0 16 0c0-4-3-10-8-11Z M12 2l-4 10 4 9 4-9Z',
    info: 'M12 2 22 12 12 22 2 12Z M12 8v.5 M12 12v4',
    conflict: 'M12 2 23 21H1Z M12 9v5 M12 17v.5'
  };
  const order = index => String(index + 1).padStart(2, '0');
  const number = value => value == null ? '—' : value.toLocaleString('ru-RU');
  const fold = value => String(value ?? '').toLowerCase().replace(/ё/g, 'е').trim();
  function filter(rows, query) {
    const terms = fold(query).split(/\s+/);
    if (!terms[0]) return rows;
    return rows.filter(row => {
      const text = fold([row.name, row.title, row.detail, row.search].join(' '));
      return terms.every(term => text.includes(term));
    });
  }
  function progress(goal) {
    if (!Number.isFinite(goal.done) || !(goal.total > 0)) return null;
    return Math.max(0, Math.min(100, goal.done / goal.total * 100));
  }

  let model = $state.raw(null), selected = $state(lastGoal);
  let attempted=false;
  let pending = $state(false), error = $state('');
  let query = $state(''), targetQuery = $state(''), limit = $state(12);
  let budget = $state();
  let queued = false, disposed = false, timer;
  const active = $derived(model?.goals.find(goal => goal.id === selected));
  const next = $derived(nextStep(active));
  const others = $derived(active?.actions.filter(row=>row!==next) ?? []);
  const actions = $derived(filter(others, query));
  const targets = $derived(filter((selected==='wisp' ? model?.choices : model?.masteries) ?? [], targetQuery));

  async function update(change = {}) {
    if (pending) {
      queued = true;
      return;
    }
    pending = true;
    error = '';
    try {
      const next = await loadGoals(change);
      if (!model || 'budget' in change || (budget ?? null) === model.budget) budget = next.budget ?? undefined;
      model = next;
      if(next.catalogIncomplete && !attempted) {
        attempted=true;
        warmPlanningCatalog().then(result=>{
          if(!disposed && result.count)update();
        }).catch(reason=>{if(!disposed)error=reason.message;});
      }
      clearTimeout(timer);
      if (!disposed && Number.isFinite(next.expires))
        timer=setTimeout(() => update(), Math.max(100, next.expires*1000 - Date.now() + 100));
      if (change.masteryId || change.targetId) targetQuery = '';
      if (change.masteryId || change.buildId || change.targetId || change.currency) query = '';
    } catch (reason) {
      model = null;
      error = reason?.message || 'Не удалось пересчитать цели.';
    } finally {
      pending = false;
      if (queued && !disposed) {
        queued = false;
        update();
      }
    }
  }

  onMount(() => {
    const refresh = () => update();
    let quoteTimer;
    const scheduleQuotes = () => {
      quoteTimer ??= setTimeout(() => { quoteTimer = undefined; refresh(); }, 850);
    };
    window.addEventListener('goals-price', scheduleQuotes);
    window.addEventListener('goals-refresh', refresh);
    refresh();
    return () => {
      disposed = true;
      clearTimeout(timer);
      clearTimeout(quoteTimer);
      window.removeEventListener('goals-price', scheduleQuotes);
      window.removeEventListener('goals-refresh', refresh);
    };
  });

  function selectGoal(id) {
    selected = lastGoal = id;
    query = targetQuery = '';
    limit = 12;
  }
  function chooseTarget(select, key) {
    const id = select.value;
    // Keep the displayed selection in sync with the last saved calculation on failure.
    select.value = model[key] ?? '';
    if (id && id !== model[key]) update({[key]: id});
  }
</script>

{#snippet links(action)}
  {#if action?.links?.some(canOpen)}
    <div class="go-links">
      {#each action.links.filter(canOpen) as link}
        <button disabled={pending || !onopen} onclick={()=>onopen(link)}>{link.label} <span aria-hidden="true">→</span></button>
      {/each}
    </div>
  {/if}
{/snippet}

{#snippet amount(goal)}
  <span class="amount">
    <strong>{number(goal.done)}</strong>{#if goal.total != null} / {number(goal.total)}{/if}
    {#if goal.unit && (goal.total != null || goal.done != null)} {goal.unit}{/if}
  </span>
{/snippet}

{#snippet refreshButton()}
  <button class="recalculate primary" disabled={pending} onclick={() => update()}>
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M20 5v6h-6 M4 19v-6h6 M20 11a8 8 0 0 0-14-4 M4 13a8 8 0 0 0 14 4"/>
    </svg>
    {pending ? 'Пересчёт…' : 'Пересчитать'}
  </button>
{/snippet}

<section class="tt-goals" aria-label="Управление целями" aria-busy={pending}>
  {#if error}
    <p class="notice problem" role="alert">{error}</p>
  {/if}
  {#if !model}
    {#if pending}<p role="status">Собираю план действий…</p>
    {:else}{@render refreshButton()}{/if}
  {:else}
    {#each model.warnings as warning, index (index)}
      <p class="notice" role="status">{warning}</p>
    {/each}
    <div class="columns">
      <section class="queue">
        <h2>Приоритет целей</h2>
        <ol>
          {#each model.goals as goal, index (goal.id)}
            {@const percent = progress(goal)}
            <li class={{chosen: goal.id === selected, paused: goal.paused}}>
              <button class="choose" aria-pressed={goal.id === selected}
                onclick={() => selectGoal(goal.id)} disabled={pending}>
                <span class="rank">{order(index)}</span>
                <span class="label">
                  <b>{goal.title}</b>
                  <span class="goal-value">
                    {@render amount(goal)}
                    {#if goal.paused}<span>Пауза</span>{/if}
                  </span>
                  <span class={['bar', {unknown: percent == null}]} aria-hidden="true">
                    {#if percent != null}<i style:width={percent + '%'}></i>{/if}
                  </span>
                </span>
              </button>
              <div class="moves">
                {#each [-1, 1] as delta (delta)}
                  {@const title = (delta < 0 ? 'Повысить приоритет' : 'Понизить приоритет') + ' · ' + goal.title}
                  <button {title} aria-label={title} disabled={pending || !model.goals[index + delta]}
                    onclick={() => update({move: goal.id, delta})}>
                    <svg viewBox="0 0 24 24" aria-hidden="true">
                      <path d={delta < 0 ? 'm5 15 7-7 7 7' : 'm5 9 7 7 7-7'}/>
                    </svg>
                  </button>
                {/each}
              </div>
            </li>
          {/each}
        </ol>
        <p>Верхняя цель первой получает свободные предметы и бюджет в плане.</p>
        <form onsubmit={event => {
          event.preventDefault();
          update({budget: budget ?? null});
        }}>
          <label for="goals-budget">Бюджет, пл.</label>
          <input id="goals-budget" type="number" step="1" min="0" placeholder="Не задан"
            bind:value={budget} disabled={pending} aria-describedby="goals-budget-help"/>
          <button disabled={pending || (budget ?? null) === model.budget}>Применить</button>
          <small id="goals-budget-help">Лимит расходов в плане</small>
        </form>
        {@render refreshButton()}
      </section>

      {#if active}
        {@const percent = progress(active)}
        <div class="route">
          <section class={['overview', {paused: active.paused}]}>
            <div class="dial">
              <svg viewBox="0 0 140 140" aria-hidden="true">
                <path class="halo" d="M70 1 139 70 70 139 1 70Z"/>
                <circle class="halo" cx="70" cy="70" r="63"/>
                <circle class="rim" cx="70" cy="70" r="55"/>
                {#if percent != null}
                  <circle class="arc" cx="70" cy="70" r="55" pathLength="100"
                    stroke-dasharray="100" stroke-dashoffset={100 - percent} transform="rotate(-90 70 70)"/>
                {/if}
                <circle class="halo" cx="70" cy="70" r="48"/>
                <path class="jewels" d="m70 1 5 6-5 6-5-6Z M70 127l5 6-5 6-5-6Z M1 70l6-5 6 5-6 5Z M127 70l6-5 6 5-6 5Z"/>
              </svg>
              <span>{percent == null ? '—' : Math.floor(percent) + '%'}</span>
            </div>
            <div class="brief">
              <h2>{active.title}</h2>
              <div class="readout">
                {@render amount(active)}
                {#if active.id === 'money' && model.currency==='platinum'}<img src="./wukong/ui/platinum.png" alt=""/>{/if}
              </div>
              <p>{active.summary}</p>
              <small class="evidence">{active.id==='money' && model.currency!=='platinum'?'Баланс последнего проверенного снимка. История сделок с платиной хранится отдельно.':evidence[active.id]}</small>
            </div>
            <button class="pause" disabled={pending} onclick={() => update(active.notStarted ? {startMoney:true} : {toggle: active.id})}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d={active.notStarted || active.paused ? 'M6 4v16l13-8Z' : 'M7 5v14 M17 5v14'}/>
              </svg>
              {active.notStarted ? 'Начать цель' : active.paused ? 'Возобновить' : 'На паузу'}
            </button>
            {#if !active.paused && (active.id==='money' || active.id==='wisp')}
              {@const money=active.id==='money'}
              {@const field=money?'amount':'quantity'}
              <form class="picker settings" onsubmit={event=>{
                event.preventDefault();
                const data=new FormData(event.currentTarget);
                update({[field]:Number(data.get('amount'))});
              }}>
                {#if money}
                  <select aria-label="Валюта и способ подсчёта" value={model.currency} disabled={pending}
                    onchange={event=>chooseTarget(event.currentTarget,'currency')}>
                    <option value="platinum">Платина · чистый доход</option>
                    <option value="credits">Кредиты · баланс</option>
                    <option value="endo">Эндо · баланс</option>
                  </select>
                {:else}
                  <input type="search" aria-label="Поиск комплекта или ресурса" placeholder="Предмет или ресурс" bind:value={targetQuery} disabled={pending}/>
                  <select aria-label="Цель сбора" disabled={pending || !targets.length}
                    value={targets.some(row=>row.id===model.targetId)?model.targetId:''} onchange={event=>chooseTarget(event.currentTarget,'targetId')}>
                    <option value="" disabled>{targets.length?'Выбрать предмет':'Нет совпадений'}</option>
                    {#each targets as target (target.id)}<option value={target.id}>{target.name}</option>{/each}
                  </select>
                {/if}
                {#key field + model[field]}
                  <input name="amount" type="number" aria-label={money?'Целевая сумма':'Количество'} min="1" max="999999999"
                    step="1" required value={model[field]} disabled={pending}/>
                {/key}
                <button disabled={pending}>Применить</button>
              </form>
            {:else if active.id === 'build' && !active.paused && model.builds.length}
              <div class="picker">
                <label for="goals-build-picker">Сохранённый билд</label>
                <select id="goals-build-picker" disabled={pending || active.paused} value={model.buildId || ''} onchange={event => chooseTarget(event.currentTarget, 'buildId')}>
                  <option value="" disabled>Выбрать билд</option>
                  {#each model.builds as build (build.id)}<option value={build.id}>{build.name}</option>{/each}
                </select>
                {#if model.buildId && canOpen(buildLink(model.buildId))}
                  <button disabled={pending || !onopen} onclick={()=>onopen(buildLink(model.buildId))}>Открыть этот билд →</button>
                {/if}
              </div>
            {:else if active.id === 'mastery' && !active.paused && model.masteries.length}
              <div class="picker">
                <input type="search" aria-label="Поиск снаряжения" placeholder="Снаряжение · RU / EN"
                  disabled={pending} bind:value={targetQuery}/>
                <select aria-label="Цель мастерства" disabled={pending || active.paused || !targets.length}
                  value={targets.some(row => row.id === model.masteryId) ? model.masteryId : ''} onchange={event => chooseTarget(event.currentTarget, 'masteryId')}>
                  <option value="" disabled>{targets.length ? 'Выбрать снаряжение' : 'Ничего не найдено'}</option>
                  {#each targets as target (target.id)}<option value={target.id}>{target.name}</option>{/each}
                </select>
              </div>
            {/if}
          </section>

          {#if next}
            <article class="next-step" data-kind={next.kind} aria-label="Следующий шаг">
              <span class="mark"><svg viewBox="0 0 24 24" aria-hidden="true"><path d={marks[next.kind] || marks.info}/></svg></span>
              <div><small>СЛЕДУЮЩИЙ ШАГ</small><h2>{next.title}</h2><p>{next.detail}</p>
                {@render links(next)}
              </div>
            </article>
          {/if}
          {#if others.length}
          <section class="plan">
            <header>
              <h2>{next ? 'Ещё по этой цели' : 'План действий'}</h2>
              {#if others.length>3}
                <label class="find">
                  <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>
                  <input type="search" aria-label="Поиск по действиям" placeholder="Поиск · RU / EN"
                    bind:value={query} oninput={() => limit = 12} disabled={pending}/>
                </label>
              {/if}
            </header>
            <ul>
              {#each actions.slice(0, limit) as action (action)}
                <li data-kind={action.kind}>
                  <span class="mark"><svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d={marks[action.kind] || marks.info}/>
                  </svg></span>
                  <div><b>{action.title}</b><p>{action.detail}</p>{@render links(action)}</div>
                </li>
              {:else}
                <li role="status">{query.trim() ? 'Нет действий по этому запросу.' : 'Нет запланированных действий.'}</li>
              {/each}
            </ul>
            {#if actions.length > limit}
              <button class="more" onclick={() => limit += 12} disabled={pending}>Показать ещё · {actions.length - limit}</button>
            {/if}
          </section>
          {/if}
        </div>
      {/if}
    </div>
  {/if}
</section>

<style>
  .tt-goals {
    --rule: #a28f605c;
    --pad: clamp(14px, 1.55vw, 24px);
    container-type: inline-size;
    font: 500 14px/1.45 var(--tt-ui);
    overflow-wrap: anywhere;
  }
  .columns {
    display: grid;
    grid-template-columns: clamp(290px, 31%, 410px) minmax(0, 1fr);
    gap: var(--tt-gap);
    align-items: start;
  }
  h2, p, ol, ul {margin: 0; padding: 0}
  h2 {font: 400 clamp(20px, 1.65vw, 26px)/1.14 var(--tt-serif); color: var(--tt-heading)}
  p, small {color: var(--tt-muted)}
  ol, ul {list-style: none}
  li, button, .goal-value, header, .readout, .picker {display: flex; align-items: center}
  button, input, select {
    min-width: 0; padding: 8px 11px; font: 600 13px/1.3 var(--tt-ui);
    border-radius: 2px; border: 1px solid #53656a;
    background: var(--tt-well); color: var(--tt-paper);
  }
  input, select {color-scheme: dark; font-weight: 500}
  input::placeholder {color: #a5b8bc}
  button {
    justify-content: center; gap: 7px; color: var(--tt-gold); border-color: #aa905f;
    background: #0c2027a6; transition: background .16s, color .16s;
  }
  button:enabled:hover {background: var(--tt-select); color: #ffebc5}
  .primary:enabled:hover {filter: brightness(1.09)}
  svg {
    display: block; flex: none; width: 18px; height: 18px;
    fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linejoin: round; stroke-linecap: round;
  }
  .notice {padding: 8px 12px; margin-bottom: var(--tt-gap); color: var(--tt-gold); background: var(--tt-well); border-left: 2px solid}
  .problem {color: var(--tt-red)}
  .queue, .overview, .plan {
    background: var(--tt-panel); box-shadow: var(--tt-panel-shadow);
    border-radius: 4px; min-width: 0; padding: var(--pad);
  }
  .queue {position: sticky; top: var(--tt-y); background: var(--tt-major)}
  .queue h2 {margin-bottom: calc(var(--pad) * .75)}
  .queue ol {margin: 0 calc(1px - var(--pad)); border-top: 1px solid var(--rule)}
  .queue li {
    position: relative; border-bottom: 1px solid var(--rule); padding-right: calc(var(--pad) * .65);
    transition: background-color .18s;
  }
  .queue li.chosen {
    background: linear-gradient(90deg, var(--tt-select), #1233359e);
    box-shadow: inset 3px 0 var(--tt-gold), inset 0 1px var(--rule), inset 0 -1px var(--rule);
  }
  .queue li:not(.chosen):has(.choose:enabled:hover) {background-color: #82e1be0d}
  .queue li button {background: none; border: 0}
  .choose {
    flex: 1; padding: clamp(13px, 2.2vh, 23px) 12px clamp(13px, 2.2vh, 23px) var(--pad);
    gap: clamp(9px, 1vw, 16px); text-align: left; color: var(--tt-paper);
  }
  .rank {color: var(--tt-bronze); font: 400 22px/1 var(--tt-serif)}
  .chosen .rank, .chosen b {color: var(--tt-heading)}
  .label {min-width: 0; flex: 1}
  .label b {font-size: clamp(13px, 1.08vw, 17px); font-weight: 650}
  .goal-value {font-size: 13px; margin: 6px 0 10px; justify-content: space-between; gap: 4px; flex-wrap: wrap}
  .goal-value, .goal-value strong {color: var(--tt-muted); font-weight: 500}
  .goal-value > span + span {color: var(--tt-gold); font-size: 12px}
  .bar, .bar i {display: block; height: 3px}
  .bar {background: #60757587}
  .bar.unknown {background: none; border-top: 1px dashed #7c9798}
  .bar i {background: var(--tt-jade); transition: width .28s}
  .moves button {padding: 6px; color: var(--tt-bronze)}
  .moves button:enabled:hover {background: #e4c3841c}
  .moves button:disabled {opacity: .23}
  .queue p {margin: 13px 0; font-size: 13px}
  form {
    display: grid; align-items: center; gap: 4px 8px;
    grid-template-columns: auto minmax(0, 1fr) auto; border-top: 1px solid var(--rule);
    padding: 13px 0 16px; font-size: 13px;
  }
  form input, form button {padding: 7px}
  form small {grid-column: 1 / -1; font-size: 12px}
  .recalculate {width: 100%; min-height: var(--tt-action)}
  .route {display: grid; min-width: 0; gap: var(--tt-gap)}
  .overview {
    display: grid; grid-template-columns: clamp(120px, 14cqw, 175px) minmax(0, 1fr) auto;
    align-items: center; gap: 14px var(--pad); background: var(--tt-major);
  }
  .brief h2 {font-size: clamp(24px, 2.48cqw, 35px)}
  .dial {position: relative; display: grid; place-items: center; color: var(--tt-jade)}
  .dial svg {width: 100%; height: auto; stroke-width: 1}
  .dial span {position: absolute; font: 400 clamp(23px, 2.85cqw, 38px)/1 var(--tt-serif)}
  .halo {stroke: #a99163a3}
  .rim, .arc {stroke-width: 5; stroke-linecap: butt}
  .rim {stroke: #455e5e}
  .arc {transition: stroke-dashoffset .35s ease}
  .jewels {stroke: var(--tt-bronze); fill: var(--tt-gold)}
  .readout {gap: 8px; margin: 10px 0 5px; font-size: clamp(16px, 1.6cqw, 22px); color: var(--tt-muted)}
  .readout strong {font-size: 1.5em; color: var(--tt-paper); font-weight: 600}
  .readout img {width: 1.15em; height: 1.15em; object-fit: contain}
  .pause {align-self: start}
  .pause svg {width: 15px; stroke-width: 2.5}
  .paused .bar i {background: var(--tt-muted)}
  .paused .dial {color: var(--tt-muted)}
  .picker {grid-column: 1 / -1; gap: 14px; padding-top: 14px; border-top: 1px solid var(--rule)}
  .picker input {flex: 0 0 42%; max-width: 42%}
  .picker select {flex: 1; width: 0}
  .settings {gap:8px; padding-bottom:0}
  .settings input[type="search"] {flex-basis:26%}
  .settings input[type="number"] {flex:0 1 112px}
  .settings button {flex:none}
  .brief {min-width:0; overflow-wrap:anywhere}
  .evidence {display:block;margin-top:8px;font-size:12px}
  .next-step {display:grid;grid-template-columns:36px minmax(0,1fr);gap:14px;padding:var(--pad);
    border:1px solid #a48a56;border-left:3px solid var(--tt-gold);border-radius:3px;
    background:linear-gradient(112deg,#24413eeb,#111e24ee 78%);box-shadow:var(--tt-panel-shadow)}
  .next-step .mark {align-self:start;background:#172b2b;color:var(--tt-gold)}
  .next-step small {color:var(--tt-gold);font-size:10px;font-weight:700;letter-spacing:.13em}
  .next-step h2 {margin:3px 0 5px}
  .go-links {display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
  .go-links button {min-height:32px;text-align:left;overflow-wrap:anywhere}
  .next-step .go-links button {background:#193b35;border-color:#81ae96;color:#d4efdc}
  .plan {padding-block: calc(var(--pad) * .75) 3px}
  header {gap: 12px; justify-content: space-between; padding-bottom: 13px; border-bottom: 1px solid var(--rule)}
  .find {position: relative; width: min(250px, 46%); color: var(--tt-muted)}
  .find input {padding-left: 35px; width: 100%}
  .find svg {position: absolute; left: 10px; top: 50%; transform: translateY(-50%); pointer-events: none}
  .plan li {padding: 16px 0; gap: 16px; align-items: flex-start; position: relative; color: var(--tt-muted)}
  .plan li + li {border-top: 1px solid #98a7a22e}
  .mark {
    display: grid; place-items: center; flex: none; width: 36px; height: 36px; position: relative;
    border: 1px solid #927f58; background: var(--tt-well); border-radius: 50%; color: var(--tt-gold);
  }
  .plan li:not(:last-child)::before {
    content: ''; position: absolute; width: 1px; top: 32px; bottom: -19px; left: 18px; background: #927f58;
  }
  .plan li b {color: var(--tt-paper); font-weight: 650; font-size: 15px}
  .plan li p {margin-top: 3px}
  [data-kind="sell"] .mark, [data-kind="craft"] .mark {color: var(--tt-jade)}
  [data-kind="buy"] .mark {color: var(--tt-sky)}
  [data-kind="conflict"] .mark, .plan [data-kind="conflict"] b {color: var(--tt-red)}
  .more {margin: 0 auto 12px}
  @container (max-width: 960px) {
    .queue, .route {--pad: 14px}
    .overview {grid-template-columns: 108px minmax(0, 1fr) auto; column-gap: 12px}
    .brief h2 {font-size: 22px}
    .pause {gap: 3px; padding: 7px}
    .queue p, form, form button, form input, .goal-value {font-size: 12px}
    .brief p, .plan li {font-size: 13px}
    .choose {gap: 8px}
    .plan li b {font-size: 14px}
    .rank {font-size: 18px}
  }
  @media (max-height: 760px) {
    .tt-goals {--pad: 14px}
    .choose {padding-block: 10px}
    .goal-value {margin: 4px 0 7px}
    .queue p {margin-block: 10px}
    form {padding-block: 10px}
    .plan li {padding-block: 12px}
  }
  @media (max-height: 650px) {
    .queue {position: static}
  }
  @container (max-width: 785px) {
    .columns {grid-template-columns: minmax(0, 1fr)}
    .queue {position: static}
  }
  @container (max-width: 480px) {
    .overview {grid-template-columns: 85px minmax(0, 1fr)}
    .pause {grid-column: 1 / -1}
    .settings input[type] {flex-basis:auto}
    header, .picker {flex-direction: column; align-items: stretch}
    .picker select, .picker input, .find {width: 100%; max-width: none}
  }
  @media (prefers-reduced-motion: reduce) {
    button, .queue li, .bar i, .arc {transition: none}
  }
</style>
