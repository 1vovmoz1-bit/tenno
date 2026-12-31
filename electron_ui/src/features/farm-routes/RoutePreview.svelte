<script>
  import { acquisitionPreview, firstStep } from './preview.mjs';
  import { collectionName } from '../collection-crafting/labels.mjs';
  let { goal, data, method, onmethod, onselect, valid } = $props();
  const view = $derived(acquisitionPreview(goal, method));
  const mode = $derived(view.picked?.key);
  const source = $derived(view.source);
  let showOthers = $state(false), limit = $state(12);
  function choose(key) { showOthers = false; limit = 12; onmethod(key); }
  const num = new Intl.NumberFormat('ru-RU', {maximumSignificantDigits:9});
  const localTime = new Intl.DateTimeFormat('ru-RU', {dateStyle:'short',timeStyle:'short'});
  const duration = seconds => [Math.floor(seconds/3600) && Math.floor(seconds/3600)+' ч',
    Math.floor(seconds%3600/60) && Math.floor(seconds%3600/60)+' мин', seconds%60 && seconds%60+' с'].filter(Boolean).join(' ') || '0 с';
</script>

{#snippet money(value)}
  <span class="platinum">{num.format(value)} <img src="./wukong/ui/platinum.png" alt="пл." /></span>
{/snippet}

{#snippet facts(s)}
  {#if s.kind === 'relic' && s.relic}<div><dt>Реликвия</dt><dd>{s.relic}</dd></div>{/if}
  {#if s.detail}<div><dt>{s.mode === 'Рыбалка' ? 'Где ловить' : s.mode === 'Добыча минералов' ? 'Что искать' : 'Детали'}</dt><dd>{s.detail}</dd></div>{/if}
  {#if s.conditions?.length}<div><dt>Условия</dt><dd>{s.conditions.join(' · ')}</dd></div>{/if}
  {#if s.rotation}<div><dt>Ротация</dt><dd>{s.rotation}</dd></div>{/if}
  {#if s.chance != null}<div><dt>Шанс</dt><dd>{num.format(s.chance)} %</dd></div>{/if}
  {#if s.expires}<div><dt>Разрыв до</dt><dd>{localTime.format(s.expires * 1000)}</dd></div>{/if}
  {#if s.available === false && !s.phase}<div><dt>Статус</dt><dd class="warn">Сейчас недоступно</dd></div>{/if}
{/snippet}

<div class="brief" aria-label="Маршрут выбранного предмета">
  <article class="next">
    <div class="eyebrow"><span aria-hidden="true">◇</span> Первый шаг {#if view.picked}<i></i>{view.picked.label}{/if}</div>
    <h3>{firstStep(mode, source, goal)}</h3>
    {#if source}
      <strong class="destination">{source.location}</strong>
      {#if source.mode && mode === 'farm' && view.picked.label === 'Фарм'}<span class="mode">{source.mode}</span>{/if}
      <dl>{@render facts(source)}</dl>
      <details class="proof"><summary>Источник и точность</summary><p>{source.source || 'Источник не указан.'}</p>
        {#if source.chance == null}<p>Вероятность не указана в источнике.</p>{/if}
        {#if source.kind === 'relic' && source.available == null}<p>Возможность вскрытия сейчас не подтверждена.</p>{/if}
      </details>
    {:else if mode === 'craft'}
      <p>Открой ингредиент, чтобы посмотреть, где его добыть.</p>
      <dl><div><dt>За сборку</dt><dd>{num.format(goal.recipe.output)} шт.</dd></div>
        {#if Number.isSafeInteger(goal.recipe.seconds)}<div><dt>В кузнице</dt><dd>{duration(goal.recipe.seconds)}</dd></div>{/if}
      </dl>
      {#each goal.recipe.ingredients as part}
        {@const child = data.items.find(row => row.id === part.id)}
        <button class="part" disabled={!child} onclick={() => onselect(part.id, true)}>{collectionName(child, part)} × {num.format(part.quantity)}</button>
      {/each}
    {:else if mode === 'buy'}
      {#if goal.price}
        <p>Ориентир за штуку: {@render money(goal.price.unit)}{goal.price.stale ? ' · устарел' : ''}</p>
        {#if goal.price.stale}<p class="warn">Свежая цена неизвестна. Стоимость покупки не рассчитана.</p>
        {:else if valid && goal.missing === 0}<p>Докупить ничего не нужно.</p>
        {:else if valid && goal.cost != null}<p>За {num.format(goal.missing)} шт.: {@render money(goal.cost)} без учёта объёма предложения.</p>
        {:else if valid}<p>Для расчёта стоимости нужен подтверждённый остаток.</p>{/if}
        <small>{goal.price.source || 'Источник котировки не указан'}</small>
      {:else}<p>Предмет можно передать в торговле. Цены продавцов в локальном кэше нет.</p>{/if}
    {:else}<p>У этого предмета нет подтверждённого источника в загруженных справочниках. Место и шанс не указаны.</p>{/if}
  </article>
  {#if method && !view.modes.some(m => m.key === method) && !(method === 'farm' && mode === 'craft')}
    <p class="warn">Запрошенный способ не подтверждён для этого предмета.</p>
  {/if}
  {#if view.modes.length > 1}
    <div class="options"><small>Способы получения</small>
      <div class="methods" role="group" aria-label="Способы получения">
        {#each view.modes as option (option.key)}
          <button aria-pressed={mode === option.key} onclick={() => choose(option.key)}>{option.label}</button>
        {/each}
      </div>
    </div>
  {/if}
  {#if view.picked?.sources?.length > 1}
    {#key goal.id + mode}
      <details class="other" bind:open={showOthers}><summary>Другие источники · {num.format(view.picked.sources.length - 1)}</summary>
        {#if showOthers}
        {#each view.picked.sources.slice(1, limit + 1) as s}
          <section><strong>{s.location}</strong><dl>{@render facts(s)}</dl><small>{s.source}</small></section>
        {/each}
        {#if view.picked.sources.length > limit + 1}<button onclick={() => limit += 12}>Ещё источники</button>{/if}
        {/if}
      </details>
    {/key}
  {/if}
</div>

<style>
  .brief {color:var(--paper);font:inherit;min-width:0}
  .next {padding:14px var(--edge) 11px;background:var(--slate);border-left:3px solid var(--jade)}
  .eyebrow,.options>small {display:flex;align-items:center;gap:8px;color:var(--jade);font:600 10px/1.35 "Segoe UI",sans-serif;letter-spacing:.12em;text-transform:uppercase}
  .eyebrow span {font-size:15px;color:var(--gold)} .eyebrow i {height:1px;width:18px;background:#a8915d}
  h3 {font:400 clamp(22px,1.9vw,30px)/1.13 var(--serif);color:var(--gold);margin:7px 0}
  .destination {color:var(--paper);font-size:16px} .mode {color:var(--muted);font-size:13px;margin-left:6px}
  dl {margin:8px 0} dl>div {display:grid;grid-template-columns:74px minmax(0,1fr);gap:10px;padding:3px 0}
  dt,small {color:var(--muted);font-size:12px} dd {margin:0;font-size:13px} p {margin:7px 0;font-size:13px}
  summary,button {cursor:pointer} .proof {font-size:12px;color:var(--muted)} summary {color:var(--gold);padding:4px 0} .proof p {font-size:12px;margin:3px 0}
  .options,.other {padding:10px var(--edge);background:#10252be8;border-top:1px solid var(--rule)}
  .options>small {color:var(--muted);font-size:9px} .methods {display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
  button {font:inherit;color:var(--paper);background:#08191f;border:1px solid #8576518a;padding:4px 9px;border-radius:2px}
  button[aria-pressed=true] {border-color:#a1bb94;color:var(--jade);background:#214342}
  .part {margin:2px 3px 2px 0;color:var(--jade)}button:focus-visible,summary:focus-visible {outline:2px solid var(--gold);outline-offset:1px}
  .other section {border-top:1px solid var(--rule);padding:9px 0}
  .warn {color:#ffd29a}.platinum {white-space:nowrap}.platinum img {height:1em;vertical-align:-.09em}
  @media(max-height:770px) {.next{padding-block:9px}.options,.other {padding-block:7px}}
</style>
