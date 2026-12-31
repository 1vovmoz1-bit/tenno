<script>
  import { catalogImage } from '../../catalog-search.mjs';
  import { categoryName, collectionName } from '../collection-crafting/labels.mjs';
  import { goalFor, planFarm, searchItems } from './planner.mjs';

  let { data, initialId = '', initialMethod = '', initialTargets = [], ontargets } = $props();

  const maxQuantity = 999999999;
  const methods = { farm: 'Фарм', relic: 'Реликвии', buy: 'Покупка' };
  const plural = new Intl.PluralRules('ru');
  const variants = { one: 'вариант', few: 'варианта', many: 'вариантов' };
  const number = new Intl.NumberFormat('ru-RU', { maximumSignificantDigits: 16 });
  const format = value => value == null ? 'Неизвестно' : number.format(value);
  const localTime = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' });
  const clock = () => Date.now() / 1000;

  let query = $state('');
  let selectedId = $derived(initialId);
  let method = $derived(initialMethod);
  let limit = $state(60);
  let now = $state(clock());
  let targets = $derived(initialTargets);
  let shelf = $state();
  let details = $state();

  const catalog = $derived.by(() => {
    const sources = [], offers = [], other = [];
    for (const item of data.items) {
      if (item.sources.length) sources.push(item);
      else if (item.price) offers.push(item);
      else other.push(item);
    }
    return sources.concat(offers, other);
  });
  const plan = $derived(planFarm(data, targets, now));
  const filtered = $derived(query.trim() ? searchItems(data.items, query) : catalog);
  const selected = $derived(selectedId
    ? filtered.find(item => item.id === selectedId) ?? plan.goals.find(goal => goal.id === selectedId) ?? filtered[0]
    : filtered[0]);
  const saved = $derived(targets.find(row => row.id === selected?.id));
  let quantity = $derived(selected && (saved?.quantity ?? 1));
  const valid = $derived(Number.isInteger(quantity) && quantity > 0 && quantity <= maxQuantity);
  const preview = $derived(selected && goalFor(selected, valid ? quantity : 1, now));
  const complete = $derived(plan.goals.filter(goal => goal.missing === 0).length);
  const groups = $derived({
    farm: preview?.sources.filter(source => source.kind === 'farm') ?? [],
    relic: preview?.sources.filter(source => source.kind === 'relic') ?? [],
  });
  const current = $derived(method || (groups.farm.length ? 'farm' : groups.relic.length ? 'relic' : preview?.price ? 'buy' : 'farm'));

  // Rebuild only at the next expiry, even when the screen stays open for hours.
  $effect(() => {
    let next = Infinity;
    for (const item of [...plan.goals, ...plan.ingredients, preview]) {
      if (item?.price?.expires > now) next = Math.min(next, item.price.expires);
      for (const source of item?.sources ?? []) {
        if (source.expires > now) next = Math.min(next, source.expires);
        if (source.cycle?.expires > now) next = Math.min(next, source.cycle.expires);
      }
    }
    if (!Number.isFinite(next)) return;
    const timer = setTimeout(() => now = clock(), Math.min(86400000, Math.max(1, Math.ceil(next * 1000 - Date.now()))));
    return () => clearTimeout(timer);
  });

  function select(id, reveal = false) {
    now = clock();
    selectedId = id;
    if (reveal) query = '';
    method = '';
    details?.scrollTo(0, 0);
  }

  function search() {
    limit = 60;
    select('');
    shelf?.scrollTo(0, 0);
  }

  function update(next) {
    now = clock();
    targets = next;
    ontargets?.(next);
  }

  function save(event) {
    event.preventDefault();
    if (!selected || !valid) return;
    const row = { id: selected.id, quantity };
    update(saved ? targets.map(target => target.id === row.id ? row : target) : [...targets, row]);
  }

  function remove(id) {
    update(targets.filter(target => target.id !== id));
  }

  function routeNames(route) {
    return [...new Map(route.entries.map(({goal}) => [goal.id, collectionName(goal)])).values()];
  }
</script>

{#snippet artwork(item, large = false)}
  {@const src = catalogImage(item.image)}
  <span class="artwork" class:large aria-hidden="true">
    {#key src}
      {#if src}
        <img src={src} alt="" loading={large ? 'eager' : 'lazy'} decoding="async"
          onerror={event => event.currentTarget.hidden = true}/>
      {/if}
      <span class="symbol" data-category={item.category}></span>
    {/key}
  </span>
{/snippet}

{#snippet platinum(value)}
  <span class="platinum">{format(value)} <img src="./wukong/ui/platinum.png" alt="пл." /></span>
{/snippet}

{#snippet evidence(source)}
  <div class="facts">
    {#if source.rotation}<span>Ротация {source.rotation}</span>{/if}
    <span class:known={source.chance != null}>
      {source.chance == null ? 'Шанс неизвестен' : 'Шанс ' + format(source.chance) + ' %'}
    </span>
    {#if source.kind === 'relic' || source.available === false}
      <span class:warning={source.available === false}>
        {source.available == null ? 'Доступность неизвестна' : source.available ? 'Доступно' : 'Сейчас недоступно'}
      </span>
    {/if}
    {#if source.expires}<span class="warning">До {localTime.format(source.expires * 1000)}</span>{/if}
  </div>
  {#if source.detail}<p>{source.detail}</p>{/if}
  <small>{source.source || 'Источник неизвестен'}</small>
{/snippet}

<div class="farm-routes">
  <header class="mast">
    <h1>Маршруты фарма</h1>
    <div class="completion">
      Выполнено целей <strong>{complete} из {plan.goals.length}</strong>
      <progress aria-label="Выполнено целей" max={plan.goals.length || 1} value={complete}></progress>
    </div>
  </header>

  {#if data.warnings?.length}
    <div role="status" class="warnings">{data.warnings.join(' ')}</div>
  {/if}

  <div class="panes">
    <section aria-label="Каталог предметов" class="catalog">
      <h2>Предметы <small>{format(filtered.length)}</small></h2>
      <label class="search">
        <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>
        <input type="search" aria-label="Поиск предметов" placeholder="Поиск · RU / EN" bind:value={query} oninput={search}/>
      </label>
      <div class="shelf" bind:this={shelf}>
        {#each filtered.slice(0, limit) as item (item.id)}
          <button class="record" aria-pressed={selected?.id === item.id} onclick={() => select(item.id)}>
            {@render artwork(item)}
            <span>{collectionName(item)}<small>{categoryName(item.category)}</small></span>
          </button>
        {:else}
          <p class="notice">{data.items.length ? 'Нет совпадений' : 'Нет данных о предметах'}</p>
        {/each}
        {#if filtered.length > limit}
          <button class="more" onclick={() => limit += 60}>Показать ещё</button>
        {/if}
      </div>
    </section>

    <section class="focus" aria-label="Способы получения" bind:this={details}>
      {#if preview}
        <div class="portrait">
          <div class="item-title">
            <small>{categoryName(preview.category)}</small>
            <h2>{collectionName(preview)}</h2>
            <span>В наличии <b>{format(preview.owned)}</b></span>
            {#if valid}
              {#if preview.missing === 0}
                <span class="known">Уже собрано</span>
              {:else}
                <span>Не хватает <b>{format(preview.missing)}</b></span>
              {/if}
            {/if}
          </div>
          {@render artwork(preview, true)}
        </div>

        <form onsubmit={save}>
          <div class="editor">
            <label for="farm-quantity">Нужно всего</label>
            <div class="stepper">
              <button type="button" aria-label="Уменьшить количество" disabled={!valid || quantity <= 1} onclick={() => quantity--}>−</button>
              <input id="farm-quantity" type="number" aria-label="Нужное количество" min="1" max={maxQuantity} step="1" required bind:value={quantity}/>
              <button type="button" aria-label="Увеличить количество" disabled={!valid || quantity >= maxQuantity} onclick={() => quantity++}>+</button>
            </div>
          </div>
          <button type="submit" class="save" disabled={!valid || saved?.quantity === quantity}>
            {saved ? saved.quantity === quantity ? 'В плане' : 'Сохранить' : 'Добавить цель'}
          </button>
          {#if !valid}<small role="alert" class="warning">Введи целое число от 1 до {format(maxQuantity)}.</small>{/if}
        </form>

        <div class="methods" role="group" aria-label="Сравнить способы">
          {#each Object.entries(methods) as [key, name] (key)}
            <button class="method" aria-pressed={current === key} onclick={() => method = key}>
              {name}
              <small>
                {#if key === 'buy'}
                  {#if !preview.price}Нет цены
                  {:else if preview.price.stale}<span class="warning">Цена устарела</span>
                  {:else}{@render platinum(preview.price.unit)} за шт.{/if}
                {:else}
                  {#if key === 'farm' && preview.recipe && !groups[key].length}Сборка
                  {:else if !groups[key].length}Нет данных
                  {:else if groups[key].every(source => source.available === false)}Недоступно
                  {:else}{format(groups[key].length)} {variants[plural.select(groups[key].length)]}{/if}
                {/if}
              </small>
            </button>
          {/each}
        </div>
        {#key preview.id + current}
          <div class="comparison">
            {#if current === 'buy'}
              {#if preview.price}
                <div class="source">
                  <div class="heading">За единицу {@render platinum(preview.price.unit)}</div>
                  {#if preview.price.stale}
                    <p class="warning">Цена устарела. Стоимость покупки не рассчитана.</p>
                  {:else if valid && preview.missing === 0}
                    <p class="known">Докупить ничего не нужно.</p>
                  {:else if valid && preview.cost != null}
                    <div class="heading">За {format(preview.missing)} шт. {@render platinum(preview.cost)}</div>
                  {:else if valid && preview.missing == null}
                    <p>Для расчёта стоимости нужен остаток в инвентаре.</p>
                  {:else if valid}
                    <p>Стоимость покупки неизвестна.</p>
                  {/if}
                  <p>Ориентир по минимальной цене без учёта объёма предложения.</p>
                  <small>{preview.price.source || 'Источник цены неизвестен'}</small>
                </div>
              {:else}
                <p class="notice">Нет данных о цене покупки.</p>
              {/if}
            {:else}
              {#each groups[current] as source (source)}
                <article class="source">
                  <div class="location">
                    <svg viewBox="0 0 32 32" aria-hidden="true">
                      <circle cx="16" cy="16" r="11"/><path d="M16 1v7m0 16v7M1 16h7m16 0h7M16 10l5 6-5 6-5-6z"/>
                    </svg>
                    <h3>{source.location}</h3>
                    {#if source.mode}<span>{source.mode}</span>{/if}
                  </div>
                  {#if source.conditions?.length}<p>{source.conditions.join(' · ')}</p>{/if}
                  {@render evidence(source)}
                </article>
              {:else}
                {#if current === 'farm' && preview.recipe}
                  <div class="source">
                    <div class="heading">Сборка в кузнице</div>
                    <p>Прямой дроп не подтверждён. Для целей с известным дефицитом в маршрут войдут недостающие материалы.</p>
                    <small>Рецепт из коллекции · на выпуск {format(preview.recipe.output)} шт.</small>
                    {#each preview.recipe.ingredients as part}
                      {@const child = data.items.find(row => row.id === part.id)}
                      <button class="ingredient" disabled={!child} onclick={() => select(part.id, true)}>
                        {collectionName(child, part)} × {format(part.quantity)}
                      </button>
                    {/each}
                  </div>
                {:else}
                <p class="notice">{current === 'farm' ? 'Нет подтверждённых мест фарма.' : 'Нет данных о награде в реликвиях.'}</p>
                {/if}
              {/each}
            {/if}
          </div>
        {/key}
      {:else}
        <p class="notice">{data.items.length ? 'Измени запрос или выбери цель из плана.' : 'Обнови справочники предметов.'}</p>
      {/if}
    </section>

    <div class="schedule">
      <section aria-label="Цели фарма" class="goals">
        <h2>Мои цели <small>{plan.goals.length}</small></h2>
        <div class="goal-list">
          {#each plan.goals as goal (goal.id)}
            <div class="goal">
              <button class="choose" aria-pressed={goal.id === selected?.id} onclick={() => select(goal.id, true)}>
                {@render artwork(goal)}
                <span>{collectionName(goal)}
                  <small class:known={goal.missing === 0}>
                    {format(goal.owned)} из {format(goal.quantity)}
                    {#if goal.missing === 0} · Готово
                    {:else if goal.missing != null} · Нужно ещё {format(goal.missing)}{/if}
                  </small>
                  {#if goal.owned != null}
                    <progress aria-label={collectionName(goal)} max={goal.quantity} value={Math.min(goal.owned, goal.quantity)}></progress>
                  {/if}
                </span>
              </button>
              <button class="remove" aria-label={'Убрать из целей ' + collectionName(goal)} title="Убрать из целей" onclick={() => remove(goal.id)}>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6"/></svg>
              </button>
            </div>
          {:else}
            <p class="notice">Выбери предмет и укажи, сколько нужно собрать.</p>
          {/each}
        </div>
      </section>

      <section aria-label="Маршруты" class="routes">
        <h2>Маршруты <small>{plan.routes.length}</small></h2>
        <div class="route-list">
          {#if plan.ingredients.length}
            <details class="materials">
              <summary>Материалы для сборки · {plan.ingredients.length}</summary>
              {#each plan.ingredients as part (part.id)}
                <button class="ingredient" onclick={() => select(part.id, true)}>
                  {collectionName(part)} · дефицит {format(part.missing)}
                </button>
              {/each}
            </details>
          {/if}
          {#each plan.routes as route, index (route.id)}
            {@const names = routeNames(route)}
            <details class="route" class:joint={names.length > 1} open={index === 0}>
              <summary>
                <span class="point" aria-hidden="true"></span>
                <span>
                  {#if names.length > 1}<small class="known">Общая миссия · целей {names.length}</small>{/if}
                  {route.location}
                  {#if route.mode}<small>{route.mode}</small>{/if}
                  <small class="summary-names">{names.join(' · ')}</small>
                </span>
              </summary>
              <div class="stops">
                {#if route.conditions?.length}<p>{route.conditions.join(' · ')}</p>{/if}
                {#each route.entries as entry (entry)}
                  {@const {goal, source} = entry}
                  <div class="stop">
                    <button onclick={() => select(goal.id, true)}>
                      {@render artwork(goal)}
                      {collectionName(goal)}
                    </button>
                    {@render evidence(source)}
                  </div>
                {/each}
              </div>
            </details>
          {:else}
            {#if !plan.goals.length}
              <div class="empty">
                <svg viewBox="0 0 128 90" aria-hidden="true">
                  <path d="M22 64 59 19l43 28-35 22H34" stroke-dasharray="3 5"/>
                  <path d="m22 52 9 12-9 12-9-12zM59 10l7 9-7 9-7-9zm43 26 9 11-9 11-9-11zM67 63l5 6-5 6-5-6z"/>
                  <circle cx="22" cy="64" r="3"/><circle cx="102" cy="47" r="3"/>
                </svg>
                <p>Здесь появятся места фарма. Если несколько целей доступны в одной миссии, они попадут в общий маршрут.</p>
              </div>
            {:else if complete === plan.goals.length}
              <p class="notice known">Все цели выполнены.</p>
            {:else}
              <p class="notice">Подходящих маршрутов нет. Проверь запасы и способы получения для каждой цели.</p>
            {/if}
          {/each}
        </div>
      </section>
    </div>
  </div>
</div>

<style>
  .farm-routes {
    --gold: var(--tt-gold, #f3cd86);
    --paper: var(--tt-paper, #f4ead5);
    --muted: var(--tt-muted, #b1c2c7);
    --jade: var(--tt-jade, #88e0c3);
    --rule: #a0b6b138;
    --serif: var(--tt-serif, Georgia, "Times New Roman", "Liberation Serif", serif);
    --slate: var(--tt-slate, url('/wukong/archive/grain.svg') 0 0/94px 94px repeat,
      linear-gradient(113deg,#253b3ce6,#14282de0 42%,#0e2027d9 95%));
    --gap: clamp(12px, 1.15vw, 19px);
    --edge: clamp(16px, 1.8vw, 30px);
    container: farm / inline-size;
    font: 14px/1.35 var(--tt-ui, "Segoe UI", Arial, sans-serif);
    font-variant-numeric: tabular-nums;
    color: var(--paper); color-scheme: dark; overflow-wrap: anywhere;
    height: 100%; min-width: 0; min-height: 0; overflow: auto;
    display: flex; flex-direction: column;
    background: var(--farm-background, linear-gradient(#07151b12,#07171b4a 95px,#07171b88 45%,#07171b22),
      url('/wukong/hero/archive-dusk.webp') 46% top/cover no-repeat,#08151c);
  }
  .farm-routes, .farm-routes * { box-sizing: border-box; scrollbar-color: #50686b #101e26; scrollbar-width: thin }
  h1, h2, p { margin: 0 }
  h1, h2 { font: 400 clamp(21px, 1.75cqw, 26px)/1.15 var(--serif); color: var(--tt-heading, #f8dfac) }
  small { display: block; font: 400 12px/1.4 var(--tt-ui, "Segoe UI", Arial, sans-serif); color: var(--muted) }
  button, input {
    margin: 0; padding: 0; font: inherit; color: inherit; border: 0; border-radius: 0;
    min-width: 0; box-shadow: none; background: none;
  }
  button, summary { cursor: pointer; transition: background-color .12s, color .12s }
  button:enabled:hover, summary:hover { background-color: #355a5d77; color: #ffe2aa }
  button:disabled { opacity: .6; cursor: default }
  button:focus-visible, input:focus-visible, summary:focus-visible { outline: 2px solid #ffd78b; outline-offset: -2px }
  svg { width: 18px; height: 18px; stroke: currentColor; fill: none; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round }
  .mast {
    display: var(--farm-heading, flex); align-items: center; gap: var(--gap); justify-content: space-between;
    position: relative; min-height: clamp(76px, 11.6vh, 118px); flex: none; padding: 0 var(--edge);
    background: linear-gradient(90deg, #0b1c22ed, #0a1c227d 29%, transparent 56%, #0b181de8 81%);
  }
  .mast::after {
    content: ''; pointer-events: none; position: absolute; inset: auto 0 0; height: 18px; transform: rotate(180deg);
    background: url('/wukong/archive/inlay.svg') 50% -2px/138px auto no-repeat,
      linear-gradient(90deg, #785d39, #e1cc94 50%, #785d39) top/100% 1px no-repeat;
  }
  h1 { font-size: clamp(28px, 2.5cqw, 40px); display: flex; align-items: center; gap: 12px; text-shadow: 0 2px 6px #030809b3 }
  h1::before { content: ''; width: 26px; height: 34px; background: url('/wukong/archive/wax.svg') center/contain no-repeat }
  .completion { color: var(--muted) }
  .completion strong { color: var(--paper); font-size: 16px; font-weight: 500; margin-left: 12px }
  progress { display: block; height: 4px; appearance: none; border: 0; width: 100%; margin-top: 7px }
  progress::-webkit-progress-bar { background-color: #07171e }
  progress::-webkit-progress-value { background: linear-gradient(90deg, #4b998d, var(--jade)) }
  .warnings { padding: 10px var(--edge) 0; font-size: 13px; max-height: 105px; overflow: auto; flex: none }
  .panes {
    display: grid; flex: 1; min-height: 0; gap: var(--gap); padding: var(--gap) var(--edge);
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.68fr) minmax(0, 1.18fr);
    grid-template-rows: minmax(0,1fr);
  }
  section {
    background: var(--slate); min-width: 0; min-height: 0; display: flex; flex-direction: column;
    border: 1px solid #a48f638c; border-radius: 4px; overflow: auto;
    box-shadow: inset 0 1px #e6debb28, 0 4px 10px #0005;
  }
  section > h2 {
    display: flex; align-items: center; gap: 10px; padding: 0 var(--gap);
    min-height: 54px; flex: none; border-bottom: 1px solid var(--rule);
  }
  h2 small { color: var(--gold); font-size: 14px }
  .notice, .empty { color: var(--muted); line-height: 1.55; margin: auto; text-align: center; padding: var(--gap); text-wrap: pretty }
  .search { display: flex; align-items: center; position: relative; margin: var(--gap) }
  .search svg { position: absolute; left: 10px; color: var(--muted); pointer-events: none }
  input { background: #0a1c24; border: 1px solid #53656a; border-radius: 2px; padding: 9px 8px 9px 36px; width: 100% }
  input::placeholder { color: #a0b2b8 }
  .shelf, .comparison, .route-list, .goal-list { overflow: auto; min-height: 100px; flex: 1 }
  .record, .choose, .stop button {
    display: flex; align-items: center; gap: 12px; text-align: left; width: 100%;
    padding: 9px var(--gap); overflow-wrap: anywhere;
  }
  .record, .goal { border-bottom: 1px solid var(--rule); min-height: clamp(59px, 7.8vh, 78px) }
  .record[aria-pressed=true], .goal:has(.choose[aria-pressed=true]) {
    color: #ffe2ad; box-shadow: inset 3px 0 var(--jade), inset 0 1px #a2976466, inset 0 -1px #a2976477;
    background: linear-gradient(100deg, #215752, #193c41);
  }
  .record small, .choose small { margin-top: 3px }
  .more { margin: 12px auto; display: block; color: var(--gold); padding: 7px 12px; border: 1px solid #a48b61 }
  .artwork {
    position: relative; display: grid; place-items: center; flex: none;
    width: 46px; height: 46px; border: 1px solid #70888663; border-radius: 2px;
    background: radial-gradient(ellipse at 50% 70%,#35545b,#0d2028);
  }
  .artwork img { position: absolute; width: 100%; height: 100%; object-fit: contain; filter: drop-shadow(0 3px 3px #01090bed) }
  .symbol {
    width: 55%; aspect-ratio: 1; background: var(--gold);
    mask: var(--shape, url('/wukong/game-guide-v2/v13.svg')) center/contain no-repeat;
  }
  .symbol[data-category=Warframes] { --shape: url('/wukong/game-guide-v2/v8.svg') }
  .symbol[data-category=Melee] { --shape: url('/wukong/game-guide-v2/v5.svg') }
  .symbol[data-category=Recipes] { --shape: url('/wukong/game-guide-v2/v14.svg'); background: #a7d6fa }
  .symbol:is([data-category=Resources], [data-category=Gems], [data-category=Ores]) {
    --shape: url('/wukong/game-guide-v2/v11.svg'); background: var(--jade);
  }
  .symbol[data-category=Components] { --shape: url('/wukong/game-guide-v2/v9.svg') }
  .artwork img:not([hidden]) + .symbol { display: none }
  .focus { background: #07171b0f; border-color: #ae9461; box-shadow: inset 0 0 0 2px #151e20, 0 6px 18px #0008 }
  .portrait {
    position: relative; display: grid; grid-template-columns: 55% 45%; align-items: center;
    min-height: clamp(167px, 25.5vh, 265px); flex: none; overflow: hidden;
    border-bottom: 1px solid #aa926680; isolation: isolate;
    background: url('/wukong/archive/diadem.svg') top center/116px auto no-repeat,
      url('/wukong/archive/grain.svg') 0 0/90px,
      radial-gradient(ellipse 38% 100% at 77% 54%,#1d434647,#08242c73 68%,transparent 97%),
      linear-gradient(90deg,#0d242bf2 3%,#11262ce6 27%,#10202844 65%,#0b171d33);
  }
  .portrait::after { content: ''; position: absolute; inset: auto 0 0; height: 1px; background: linear-gradient(90deg,transparent,#f5d490,transparent) }
  .item-title { padding: 23px 0 18px var(--edge); position: relative; z-index: 1 }
  .item-title small { color: var(--gold); letter-spacing: .12em; text-transform: uppercase; font-size: 11px }
  .item-title h2 { font-size: clamp(25px, 2.3cqw, 38px); color: #fff0cb; margin: 9px 0 15px; line-height: 1.08; text-shadow: 0 2px 6px #0008 }
  .item-title span { display: block; color: var(--muted); margin-top: 4px }
  .item-title b { font-weight: 500; color: var(--paper); margin-left: 4px }
  .large { width: 100%; height: 100%; border: none; background: none }
  .large::before, .large::after { content: ''; position: absolute; border-radius: 50%; width: min(81%, 21.5vh); aspect-ratio: 1; z-index: -1 }
  .large::before {
    border: 1px solid #c7b58166; box-shadow: 0 0 0 4px #0e292c88,0 0 0 5px #bdae7952,inset 0 0 25px #0a161c88;
    background: repeating-conic-gradient(#dbcd9499 0deg 1deg,transparent 1deg 10deg);
    mask: radial-gradient(closest-side,transparent 94%,black 95%);
  }
  .large::after { width: min(70%, 18.5vh); border: 1px dashed #e2dba253 }
  .large img { filter: drop-shadow(0 12px 7px #030c10bb) drop-shadow(0 1px 3px #0006) }
  .large .symbol { width: 40% }
  form {
    display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; flex: none; flex-wrap: wrap;
    padding: var(--gap) var(--edge); background: var(--slate); border-bottom: 1px solid var(--rule);
  }
  .editor { display: flex; align-items: center; gap: 10px; flex-wrap: wrap }
  .editor label { color: var(--muted); font-size: 13px }
  .stepper { display: flex; border: 1px solid #627674; border-radius: 2px; height: 38px; background: #0a1c24 }
  .stepper button { width: 32px; font-size: 18px; color: var(--gold) }
  .stepper input { width: 86px; text-align: center; padding: 0 2px; border: solid var(--rule); border-width: 0 1px; appearance: textfield }
  .stepper input::-webkit-inner-spin-button, .stepper input::-webkit-outer-spin-button { appearance: none; margin: 0 }
  .save {
    min-height: 38px; padding: 6px 18px; min-width: 142px; color: #221a11; border: 1px solid #d5b17b; font-weight: 600;
    background: linear-gradient(180deg,#ffecb388,transparent 16%,transparent 78%,#9f672966),linear-gradient(104deg,#c99452,#efd499 42%,#ddb372 73%,#eac88c);
    box-shadow: inset 0 0 0 1px #fff2bd3d; clip-path: polygon(0 0,calc(100% - 8px) 0,100% 8px,100% 100%,8px 100%,0 calc(100% - 8px));
  }
  .save:enabled:hover { color: #120f08; filter: brightness(1.11) }
  .save:focus-visible { outline-color: #173a3e; outline-offset: -4px }
  form small { width: 100% }
  .methods { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); flex: none; background: #0b1c25f2 }
  .method { min-height: 65px; padding: 8px 3px; border-bottom: 1px solid var(--rule); font-weight: 500 }
  .method + .method { border-left: 1px solid var(--rule) }
  .method small { margin-top: 4px }
  .method[aria-pressed=true] { color: var(--gold); background: linear-gradient(#214a48a1,#1b4446); box-shadow: inset 0 -2px var(--gold) }
  .materials { padding: 12px; border-bottom: 1px solid var(--rule) }
  .materials summary { display: flex; justify-content: space-between; cursor: pointer; color: var(--gold) }
  .ingredient { display: block; text-align: left; color: var(--jade); padding: 7px 0 }
  .ingredient:hover { text-decoration: underline }
  .comparison { background: linear-gradient(#10252de6, #10252dac 40%, #07171b14 94%) }
  .source { padding: var(--gap) var(--edge); border-bottom: 1px solid var(--rule); background: var(--slate) }
  .location { display: flex; flex-wrap: wrap; align-items: center; gap: 5px 10px; margin-bottom: 12px }
  .location svg { width: 23px; height: 23px; color: var(--gold); stroke-width: 1.3 }
  .location h3 { margin: 0; color: var(--tt-heading, #f8dfac); font: 400 clamp(21px, 1.6cqw, 25px)/1.15 var(--serif) }
  .location span { margin-left: auto; font-size: 13px; color: var(--jade) }
  .source .facts { margin: 8px 0 }
  .source > small { padding-top: 9px; margin-top: 11px; border-top: 1px solid var(--rule) }
  .comparison::after {
    content: ''; display: block; height: 26px; margin: 12px auto; max-width: 76%;
    background: url('/wukong/archive/flow.svg') center/50px auto no-repeat,
      linear-gradient(90deg, transparent, #bba475aa 38%, transparent 42%, transparent 58%, #bba475aa 62%, transparent) center/100% 1px no-repeat;
  }
  .heading, .facts { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px }
  .heading { justify-content: space-between; font-size: 16px; color: var(--gold); margin-bottom: 7px }
  .heading > span { color: var(--paper); font-size: 14px }
  .platinum { white-space: nowrap; color: var(--paper) }
  .platinum img { width: 16px; height: 16px; vertical-align: -3px }
  .facts { font-size: 13px; color: var(--muted) }
  .source p, .stops > p, .stop p { margin: 6px 0; line-height: 1.45 }
  .stop small { margin-top: 6px }
  .schedule { display: grid; min-height: 0; grid-template-rows: minmax(0, .8fr) minmax(0, 1.2fr); gap: var(--gap) }
  .goal { display: flex; align-items: stretch }
  .choose { padding-right: 0 }
  .choose > span:last-child { flex: 1 }
  .remove { flex: none; width: 36px; color: var(--muted) }
  .remove:enabled:hover { color: #ffb59d; background: #96372644 }
  .routes { background: url('/wukong/archive/diadem.svg') top center/90px auto no-repeat, var(--slate) }
  .route-list { padding: 0 var(--gap) }
  .route { border-bottom: 1px solid var(--rule) }
  summary { display: grid; grid-template-columns: 14px minmax(0, 1fr) 12px; gap: 10px; align-items: start; padding: 13px 0; color: var(--gold) }
  summary small { margin-top: 3px }
  .point { margin: 5px 0 0 2px; width: 10px; height: 10px; transform: rotate(45deg); border: 1px solid var(--gold); box-shadow: inset 0 0 0 2px #13252a; background: #c4a977 }
  .joint .point { border-color: var(--jade); background: var(--jade) }
  .joint summary .known { margin: 0 0 4px }
  summary::after { content: ''; width: 7px; height: 7px; transform: rotate(45deg); border: solid #c9c0a3; border-width: 0 1px 1px 0; margin-top: 4px }
  details[open] summary::after { transform: rotate(225deg); margin-top: 8px }
  .route[open] .summary-names { display: none }
  .stops { position: relative; padding-left: 23px; padding-bottom: 12px; font-size: 13px }
  .stops::before { content: ''; position: absolute; inset: -10px auto 10px 6px; width: 1px; background: linear-gradient(#ab976b, transparent) }
  .stop + .stop { margin-top: 8px; padding-top: 6px; border-top: 1px solid var(--rule) }
  .stop button { padding: 4px 0; gap: 8px; font-size: 14px }
  .stop .artwork { width: 32px; height: 32px }
  .stop .facts { margin-top: 4px }
  .empty { max-width: 330px; padding-top: 0 }
  .empty svg { display: block; margin: 4px auto; width: 115px; height: 86px; color: #e3c28b; stroke-width: 1.4 }
  .known, .item-title .known { color: var(--jade) }
  .warning, .warnings { color: #ffcb92 }
  @container farm (max-width: 1190px) {
    .editor { display: grid; gap: 4px }
    form { padding-block: 10px }
    .record, .choose { gap: 8px; font-size: 13px }
    .artwork:not(.large) { width: 38px; height: 38px }
    .stepper button { width: 26px }
    .save { min-width: 126px; padding: 6px 9px; font-size: 13px }
    .search { margin: 10px }
    input { font-size: 13px }
    .methods small { font-size: 11px }
  }
  @container farm (max-width: 990px) {
    .panes { padding-inline: 10px; gap: 10px }
    .panes, .schedule { --gap: 10px; --edge: 12px }
    .remove { width: 28px }
    .item-title h2 { font-size: 23px }
    .item-title span { font-size: 13px }
    .stop .artwork { width: 29px; height: 29px }
    .source, .notice, .empty { font-size: 13px }
  }
  @media (max-height: 770px) {
    .mast { min-height: 66px }
    section > h2 { min-height: 44px }
    .portrait { min-height: 154px }
    .large::before { width: min(81%, 136px) }
    .large::after { width: min(70%, 118px) }
    .item-title { padding-block: 19px 12px }
    .item-title h2 { margin: 5px 0 8px; font-size: clamp(22px, 2.3cqw, 28px) }
    .item-title span { font-size: 13px; margin-top: 2px }
    .method { min-height: 54px; padding-block: 6px }
    .record, .choose { padding-block: 6px }
    .stepper { height: 34px }
    .save { min-height: 34px }
    .empty svg { height: 65px }
    .source { padding-block: 10px }
    .location { margin-bottom: 8px }
    .source > small { padding-top: 6px; margin-top: 8px }
    .warnings { padding-top: 5px; max-height: 70px }
  }
  @container farm (max-width: 780px) {
    .panes { grid-template-columns: minmax(0, .72fr) minmax(0, 1.2fr); grid-template-rows: max(475px, 70vh) auto; flex: auto }
    .schedule { grid-column: 1 / -1; grid-template-columns: minmax(0, .8fr) minmax(0, 1fr); grid-template-rows: auto }
    .schedule section { max-height: 480px }
  }
  @container farm (max-width: 590px) {
    .mast { padding: 16px; flex-wrap: wrap; background-color: #0b181dcc }
    .panes, .schedule { display: flex; flex-direction: column }
    .panes section { flex: none }
    .catalog { max-height: 340px }
    .comparison { max-height: 400px }
  }
</style>
