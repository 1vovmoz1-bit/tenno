<script>
  import { categoryName, collectionName, searchCollection, craftMenu } from './labels.mjs';
  import { catalogImage } from '../../catalog-search.mjs';
  import { deficit, ranked } from './deficit.mjs';
  import { planCrafts } from './planner.mjs';

  let { adapter, initialTarget = null, initialTargets = [], ontargets, onreserve, onfarm } = $props();
  const modes = { craft: 'Крафт', mastery: 'Мастерство' };
  const labels = { mastered: 'Освоено', unmastered: 'Не освоено', unknown: 'Неизвестно' };
  const number = new Intl.NumberFormat('ru-RU');
  const format = value => value == null ? 'Неизвестно' : number.format(value);
  const problems = {
    'unknown-item': 'Нет данных о предмете',
    'missing-recipe': 'Состав неизвестен', 'invalid-recipe': 'Ошибка в рецепте',
    cycle: 'Циклический рецепт', 'invalid-quantity': 'Некорректное количество',
    limit: 'Превышен предел расчёта',
  };

  function duration(seconds) {
    if (seconds == null) return 'Неизвестно';
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor(seconds / 60) % 60;
    const rest = seconds % 60;
    return [hours && format(hours) + ' ч', minutes && minutes + ' мин', rest && rest + ' с']
      .filter(Boolean).join(' ') || '0 с';
  }

  let data = $state.raw({items: [], writable: false});
  let loading = $state(true);
  let error = $state('');
  let markError = $state('');
  let selectedId = $state('');
  let targets = $state.raw([]);
  let query = $state('');
  let mode = $state('craft');
  let status = $state('');
  let stock = $state('');
  let sort = $state('');
  let now = $state(Date.now()/1000);
  let limit = $state(60);
  let request = 0;
  let planPanel = $state();

  async function load(source) {
    const current = ++request;
    loading = true;
    error = markError = '';
    try {
      const result = await source.load();
      if (current === request) {data = result; now=Date.now()/1000;}
    } catch {
      if (current === request) error = 'Не удалось загрузить коллекцию. Повтори запрос.';
    } finally {
      if (current === request) loading = false;
    }
  }

  $effect(() => {
    data = {items: [], writable: false};
    targets = initialTargets.map(({id, quantity}) => ({id, quantity}));
    reset(initialTarget?.id ?? '');
    if (initialTarget?.id) mode=initialTarget.mode;
    load(adapter);
    return () => { request++; };
  });

  function reset(id = '') {
    query = status = stock = sort = '';
    if (id) mode = 'craft';
    limit = 60;
    selectedId = id;
  }

  function mark(event) {
    markError = '';
    try {
      const id = selected.id;
      const updated = adapter.setMastery(id, event.currentTarget.value || null);
      if (status && updated.items.find(item => item.id === id).mastery.status !== status) {
        status = '';
        selectedId = id;
      }
      data = updated;
    } catch {
      event.currentTarget.value = manual;
      markError = 'Не удалось сохранить отметку. Проверь доступ к хранилищу.';
    }
  }

  function change(id, delta) {
    const next = targets.map(t => t.id === id ? {...t, quantity: t.quantity + delta} : t);
    if (!next.some(t => t.id === id) && delta > 0) next.push({id, quantity: delta});
    targets = next.filter(t => t.quantity > 0);
    ontargets?.(targets);
  }

  const items = $derived(data.items);
  const byId = $derived(new Map(items.map(item => [item.id, item])));
  const equipment = $derived(items.filter(i => i.kind === 'item'));
  const mastered = $derived(equipment.filter(i => i.mastery.status === 'mastered').length);
  const recipes = $derived(craftMenu(byId));
  const crafting = $derived(mode === 'craft');
  // Expire only real quotes and fissures. Do not fetch a new snapshot on a clock.
  $effect(()=>{
    let next=Infinity;
    for(const item of items) {
      if(item.purchase?.expires>now)next=Math.min(next,item.purchase.expires);
      for(const source of item.origins??[]) if(source.expires>now)next=Math.min(next,source.expires);
    }
    if(!Number.isFinite(next))return;
    const timer=setTimeout(()=>now=Date.now()/1000,Math.min(2147483647,Math.max(100,next*1000-Date.now()+50)));
    return ()=>clearTimeout(timer);
  });
  const ordered = $derived.by(()=>{
    const scores=new Map();
    const rows=ranked(crafting ? recipes : equipment,sort,byId,now,scores);
    return {rows,scores};
  });
  const units={cost:' пл.',ready:' поз. не хватает',shared:' поз. вместе',chance:'%'};

  const filtered = $derived(searchCollection(ordered.rows, query).filter(item => {
    if (status && item.mastery.status !== status) return false;
    const source = crafting ? item.blueprint : item;
    return !stock || (stock === 'owned' ? source?.owned === true : source?.owned === false);
  }));
  const targetMissing = $derived(!!initialTarget?.id && selectedId===initialTarget.id && !query && !stock && !status &&
    mode===initialTarget.mode && !filtered.some(row=>row.id===selectedId));
  const selected = $derived(targetMissing ? undefined : byId.get((filtered.find(i => i.id === selectedId) ?? filtered[0])?.id));
  const manual = $derived(selected?.mastery.source === 'manual' ? selected.mastery.status : '');
  const single = $derived(selected?.recipe ? planCrafts(items, [{id: selected.id, quantity: 1}]) : null);
  const plan = $derived(planCrafts(items, targets));
  const one = $derived(single && deficit(single,byId,now));
  const all = $derived(deficit(plan,byId,now));

  // Compute contributions once per plan, including nested and repeated ingredients.
  const contributions = $derived.by(() => {
    const uses = new Map();
    function collect(node, root) {
      for (const part of node.children) {
        if (!uses.has(part.id)) uses.set(part.id, new Map());
        const totals = uses.get(part.id);
        totals.set(root.id, (totals.get(root.id) ?? 0) + part.required);
        collect(part, root);
      }
    }
    for (const root of plan.roots) collect(root, root);
    return uses;
  });

  function stockLabel(item) {
    if (item.quantity != null) return format(item.quantity);
    if (item.owned === true) return 'есть, количество неизвестно';
    return item.owned === false ? 'нет' : 'неизвестно';
  }

  function partLabel(name, parent) {
    // Drop only the repeated product prefix, never the identity of a shared part.
    const product = collectionName(parent);
    for (const prefix of [product + ' · ', product + ': ']) {
      if (name.startsWith(prefix)) return name.slice(prefix.length);
    }
    return name;
  }

  const missing = $derived(plan.missing.filter(row => row.missing > 0));
  const unknown = $derived(plan.missing.filter(row => row.missing == null));
  const parts = $derived(single?.roots[0]?.children ?? []);

  function glyph(item) {
    if (item?.kind === 'blueprint') return 'blueprint';
    if (item?.kind === 'component') return categoryName(item.category) === 'Ресурсы' ? 'resource' : 'part';
    if (item?.category === 'Warframes') return 'frame';
    return item?.category === 'Melee' ? 'melee' : 'weapon';
  }
</script>

{#snippet symbol(item)}
  <span class="glyph" data-symbol={glyph(item)} aria-hidden="true"></span>
{/snippet}

{#snippet artwork(item, lazy = false)}
  {@const src = catalogImage(item?.image)}
  {#key src}
    {#if src}
      <img class="art" src={src} alt="" loading={lazy ? 'lazy' : 'eager'} decoding={lazy ? 'async' : 'sync'}
        onerror={event => event.currentTarget.hidden = true}/>
    {/if}
    {@render symbol(item)}
  {/key}
{/snippet}

{#snippet totals(summary)}
  <div class="totals">
    <span>Кредиты<b>{format(summary.credits)}</b></span>
    <span title="Сумма времени всех запусков, включая вложенные рецепты">Время сборки<b>{duration(summary.seconds)}</b></span>
  </div>
{/snippet}

{#snippet shortageTotal(summary)}
  <p class="stock-note">Не хватает · {summary.total==null?'нет полных данных':format(summary.total)+' шт.'}
    {#if summary.total!==0} · Докупить · {summary.cost==null?'нет полной цены':format(summary.cost)+' пл.'}{/if}
    {#if summary.shared} · В одной миссии · {summary.shared} поз.{/if}
  </p>
{/snippet}

{#snippet acquisition(row)}
  {#if row}
    <small class="acquire">Докупить · {row.price==null?'цена неизвестна':format(row.price)+' пл.'}</small>
    {#each row.sources.slice(0,2) as source}
      <small class="acquire">{source.relic ? source.relic+' · ' : ''}{source.location}{source.rotation?' · '+source.rotation:''}{source.chance!=null?' · '+format(source.chance)+'%':''}</small>
    {:else}<small class="acquire">Источник не подтверждён</small>{/each}
    {#if onfarm && row.totalNeeded != null}
      <button class="farm-link" type="button" aria-label={'Где добыть: ' + collectionName(byId.get(row.id))}
        onclick={() => onfarm(row.id, row.totalNeeded, selected?.id, mode)}>Где добыть <span aria-hidden="true">→</span></button>
    {/if}
  {/if}
{/snippet}

{#snippet issues(summary)}
  {#each summary.issues.filter(issue => issue.code !== 'unknown-stock') as issue (issue)}
    <p class="warning">{problems[issue.code] ?? 'Расчёт неполный'} · {issue.name || collectionName(byId.get(issue.id))}</p>
  {/each}
{/snippet}

{#snippet branch(nodes, parent, depth)}
  <ul class="tree" class:nested={depth > 0} style:--count={Math.min(5,nodes.length)}>
    {#each nodes as node (node)}
      {@const part = byId.get(node.id)}
      {@const ready = node.used === node.required}
      {@const uncertain = node.used === null}
      <li class:expanded={node.children.length > 0}>
        <div class="piece" class:ready class:uncertain class:missing={!uncertain && node.missing > 0}
          title={node.name + ' · ' + (part ? stockLabel(part) : 'остаток неизвестен')}>
          <div class="part-art" class:blueprint={part?.kind === 'blueprint'}>{@render artwork(part)}</div>
          <span class="part-name">{partLabel(node.name, parent)}</span>
          <b class="stock" aria-label={uncertain ? 'Остаток неизвестен, нужно ' + node.required : 'Есть ' + node.used + ' из ' + node.required}>
            <span aria-hidden="true">{ready ? '✓' : uncertain ? '?' : node.batches ? '◇' : '−'}</span>
            {uncertain ? 'Нужно ' + format(node.required) : format(node.used) + ' / ' + format(node.required)}
          </b>
          <small class="part-state">
            {#if uncertain}Нет данных
            {:else if ready}В наличии
            {:else if node.batches > 0}Собрать ×{node.batches}
            {:else if node.missing > 0}Не хватает {format(node.missing)}
            {:else}Проверить{/if}
          </small>
          {#if node.missing>0}<small>По рецепту всего −{format(one.rows.get(node.id)?.missing)}</small>
            {@render acquisition(one.rows.get(node.id))}
          {/if}
        </div>
        {#if node.children.length}
          {@render branch(node.children, part, depth + 1)}
        {/if}
      </li>
    {/each}
  </ul>
{/snippet}

<div class="collection">
  <header class="mast">
    <h1>Коллекция и крафт</h1>
    <div class="progress">
      <span>Освоено <b>{mastered} из {equipment.length}</b></span>
      <progress aria-label="Освоено предметов" max={equipment.length || 1} value={mastered}></progress>
    </div>
    {#if onreserve && targets.length}
      <button class="jump-plan" onclick={()=>planPanel?.scrollIntoView({block:'end'})}>План крафта · {targets.length} ↓</button>
    {/if}
    <button class="refresh" disabled={loading} onclick={() => load(adapter)}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2 6M20 4v7h-7"/></svg>
      {loading ? 'Загрузка…' : 'Обновить'}
    </button>
  </header>

  {#if error}
    <p role="alert" class="notice">{error}</p>
  {:else if loading}
    <p role="status" class="notice">Загружаю коллекцию…</p>
  {:else if !items.length}
    <p class="notice">В коллекции пока нет данных.</p>
  {:else}
    {#if targetMissing}<p role="status" class="notice">Предмет цели не найден в этой версии коллекции. Другой предмет не выбран.</p>{/if}
    <div class="panes">
      <section class="library" aria-label="Коллекция">
        <div class="line">
          <h2>{crafting ? 'Чертежи' : 'Коллекция'} <small>{filtered.length}</small></h2>
          <button class="subtle" disabled={!(query || stock || status || sort)} onclick={() => reset()}>Сбросить</button>
        </div>
        <div class="filters">
          <label class="search">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6.8"/><path d="m15 15 6 6"/></svg>
            <input type="search" aria-label="Поиск по названию" placeholder="Поиск по названию" bind:value={query} oninput={() => limit = 60} />
          </label>
          <div class="selects" class:craft-filter={crafting}>
            {#if !crafting}
              <select aria-label="Мастерство" bind:value={status} onchange={() => limit = 60}>
                <option value="">Мастерство</option>
                {#each Object.entries(labels) as [key, label] (key)}<option value={key}>{label}</option>{/each}
              </select>
            {/if}
            <select aria-label={crafting ? 'Наличие чертежа' : 'Наличие предмета'} bind:value={stock} onchange={() => limit = 60}>
              <option value="">{crafting ? 'Все рецепты' : 'Все предметы'}</option>
              <option value="owned">{crafting ? 'Чертёж в наличии' : 'В наличии'}</option>
              <option value="absent">{crafting ? 'Нет чертежа' : 'Нет в наличии'}</option>
            </select>
          </div>
        </div>
        <div class="ordering">
          <select aria-label="Сортировка коллекции" bind:value={sort} onchange={()=>limit=60}>
            <option value="">По каталогу</option>
            <option value="mastery">Сначала неосвоенные</option>
            {#if crafting}
              <option value="ready">Меньше недостающих позиций</option>
              <option value="cost">Дешевле докупить</option>
              <option value="chance">Выше лучший шанс добычи</option>
              <option value="shared">Больше позиций в одной миссии</option>
            {/if}
          </select>
        </div>
        <div class="kinds">
          {#each Object.entries(modes) as [key, label] (key)}
            <button aria-pressed={mode === key} onclick={() => {
              selectedId = selected?.id ?? '';
              mode = key;
              status = stock = sort = '';
              limit = 60;
            }}>{label}</button>
          {/each}
        </div>
        <div class="shelf">
          {#each filtered.slice(0, limit) as item (item.id)}
            {@const source = crafting ? item.blueprint : item}
            <button class="record" aria-pressed={selected?.id === item.id} onclick={() => selectedId = item.id}>
              <span class="tile">{@render artwork(item, true)}</span>
              <span class="title">{crafting ? item.title : collectionName(item)}
                <small class:covered={crafting ? source?.owned : item.mastery.status === 'mastered'}>
                  {categoryName(item.category)}
                  {#if !crafting || sort==='mastery'} · {labels[item.mastery.status]}
                  {:else if sort}
                    {@const score=ordered.scores.get(item.id)}
                    · {score==null?'—':format(score)+units[sort]}
                  {/if}
                </small>
              </span>
              {#if source}
                <span class="qty" title={crafting ? 'Чертежей в наличии' : 'Предметов в наличии'}>{source.quantity == null ? (source.owned ? 'Есть' : '?') : '×' + format(source.quantity)}</span>
              {/if}
            </button>
          {:else}
            <p class="notice">{crafting && !recipes.length ? 'Нет подтверждённых рецептов. Обнови данные в разделе «Справочник».' : 'Нет совпадений'}</p>
          {/each}
          {#if filtered.length > limit}
            <button class="more" onclick={() => limit += 60}>Показать ещё</button>
          {/if}
        </div>
      </section>

      <section class="details" aria-label="Карточка предмета">
        {#if selected}
          <div class="hero">
            <div class="seal">
              <div class="dial" aria-hidden="true"></div>
              {@render artwork(selected)}
            </div>
            <div>
              <small>{categoryName(selected.category)}</small>
              <h2>{collectionName(selected)}</h2>
              {#if selected.quantity != null || selected.owned != null}
                <span>В наличии · {stockLabel(selected)}</span>
              {/if}
              {#if crafting && selected.mastery.status !== 'unknown'}
                <span class:covered={selected.mastery.status === 'mastered'}>{labels[selected.mastery.status]}{manual ? ' · вручную' : ''}</span>
              {/if}
            </div>
          </div>
          {#if !crafting && selected.kind === 'item'}
            <div class="mastery">
              <div>
                <small>Мастерство</small>
                <b class:covered={selected.mastery.status === 'mastered'}>{labels[selected.mastery.status]}</b>
                <small>{manual ? 'Вручную' : selected.xp ? 'По опыту профиля' : 'Нет данных об опыте'}
                  {#if manual && selected.xp} · По опыту — {labels[selected.xp]}{/if}
                </small>
              </div>
              <label>Ручная отметка
                <select aria-label="Ручная отметка" value={manual} onchange={mark} disabled={!data.writable}>
                  <option value="">Автоматически</option>
                  <option value="mastered">Освоено</option>
                  <option value="unmastered">Не освоено</option>
                </select>
              </label>
            </div>
            {#if !data.writable}<p class="warning">Хранилище отметок недоступно. Показаны данные об опыте профиля.</p>{/if}
            {#if markError}<p class="warning" role="alert">{markError}</p>{/if}
          {/if}
          {#if single}
            <div class="line recipe-title">
              <h3>Компоненты</h3>
              <small>Есть / нужно</small>
            </div>
            <div class="ingredients">
              {#if single.issues.some(issue => issue.code === 'unknown-stock')}
                <p class="stock-note" role="status">Синхронизируй инвентарь, чтобы уточнить остатки.</p>
              {/if}
              {@render issues(single)}
              {@render shortageTotal(one)}
              {#if single.roots.length}
                {@render branch(parts, selected, 0)}
                {#if !single.roots[0].children.length && !single.issues.length}
                  <p>Рецепт без компонентов</p>
                {/if}
              {/if}
            </div>
            <div class="craft">
              {#if selected.recipe.output > 1}<small>За одну сборку · {selected.recipe.output} шт.</small>{/if}
              {@render totals(single)}
              <button class="gold" onclick={() => change(selected.id, 1)}>
                {targets.some(t => t.id === selected.id) ? 'Добавить ещё 1 шт.' : 'Добавить в план'}
              </button>
            </div>
          {:else}
            <div class="notice">
              <h3>Состав неизвестен</h3>
              <p>Для этой позиции нет данных о рецепте.</p>
            </div>
          {/if}
        {:else}
          <div class="notice"><button onclick={() => reset()}>Сбросить фильтры</button></div>
        {/if}
      </section>

      <section class="plan" bind:this={planPanel} aria-label="План крафта">
        <div class="line">
          <h2>План крафта <small>{targets.length}</small></h2>
          <button class="subtle" disabled={!targets.length} onclick={() => { targets = []; ontargets?.(targets); }}>Очистить</button>
        </div>
        {#if targets.length}
          <div class="plan-body">
            {#each targets as target (target.id)}
              {@const item = byId.get(target.id)}
              {@const name = collectionName(item)}
              <div class="target">
                <button class="jump" disabled={!item} onclick={() => reset(target.id)}>
                  <span class="preview">{@render artwork(item)}</span>{name}
                </button>
                <div class="stepper">
                  <button aria-label={'Уменьшить — ' + name} onclick={() => change(target.id, -1)}>−</button>
                  <b>{target.quantity}</b>
                  <button aria-label={'Увеличить — ' + name} onclick={() => change(target.id, 1)}>+</button>
                </div>
              </div>
            {/each}
            <div class="divider"></div>
            {@render issues(plan)}
            {@render shortageTotal(all)}
            {#if missing.length}
              <h3>Не хватает</h3>
              <div class="shortages" aria-live="polite">
                {#each missing as row (row.id)}
                  {@const sources = contributions.get(row.id)}
                  <div class="shortage">
                    <div class="need">
                      <span class="preview">{@render artwork(byId.get(row.id))}</span>
                      <span>{row.name}</span><b class="short">−{format(row.missing)}</b>
                    </div>
                    <progress aria-label={row.name} value={row.required - row.missing} max={row.required}></progress>
                    <small>Есть {format(row.required - row.missing)} из {format(row.required)}</small>
                    {@render acquisition(all.rows.get(row.id))}
                    {#if sources?.size > 1}
                      <div class="shared">
                        <small>Общий компонент</small>
                        {#each [...sources] as [id, quantity] (id)}
                          <small>{collectionName(byId.get(id))} <span>×{format(quantity)}</span></small>
                        {/each}
                      </div>
                    {/if}
                  </div>
                {/each}
              </div>
            {:else if !plan.issues.length}
              <p class="covered">Компонентов хватает на весь план.</p>
            {/if}
            {#if unknown.length}
              <details class="unverified">
                <summary>Без данных об остатке · {unknown.length}</summary>
                {#each unknown as row (row.id)}<p>{row.name} · нужно {format(row.required)}</p>{/each}
              </details>
            {/if}
          </div>
          <div class="sum">
            <h3>Итого по плану</h3>
            {@render totals(plan)}
            {#if onreserve}
              <button class="gold" disabled={!plan.roots.length} onclick={()=>onreserve(plan, byId)}>Проверить резервы</button>
            {:else}
              <small>Расчёт не меняет инвентарь и не создаёт резервов.</small>
            {/if}
          </div>
        {:else}
          <div class="notice plan-empty">
            <h3>План пуст</h3>
            <p>Добавь чертёж, чтобы увидеть общий список недостающих деталей.</p>
          </div>
        {/if}
      </section>
    </div>
  {/if}
</div>

<style>
  .collection {
    --gold: var(--tt-gold, #f3cd86);
    --paper: var(--tt-paper, #f4ead5);
    --muted: var(--tt-muted, #b1c2c7);
    --jade: var(--tt-jade, #88e0c3);
    --rule: #a0b6b132;
    --serif: var(--tt-serif, Georgia, "Times New Roman", "Liberation Serif", serif);
    --gap: clamp(12px, 1.25vw, 21px);
    container: collection / inline-size;
    color: var(--paper);
    font: 14px/1.35 var(--tt-ui, "Segoe UI", Arial, sans-serif);
    font-variant-numeric: tabular-nums;
    height: 100%; min-height: 0; overflow: auto;
    background: linear-gradient(#07151b38,#07171bbd 95px,#07171bd9 45%,#07171b88),
      url('/wukong/hero/archive-dusk.webp') 46% top/cover no-repeat,#08151c;
    display: flex; flex-direction: column;
  }
  .collection, .collection * { box-sizing: border-box; scrollbar-color: #50686b #101e26; scrollbar-width: thin }
  h1, h2, h3 { margin: 0; font: 400 24px/1.15 var(--serif); color: var(--tt-heading, #f8dfac) }
  h3 { font-size: 21px }
  small { display: block; font-size: 12px; color: var(--muted) }
  p { margin: 8px 0 }
  button, select, input {
    font: inherit; color: inherit; border-radius: 2px; min-width: 0;
    background: #0c2029; border: 1px solid #53656a; padding: 8px 10px;
  }
  select, button { cursor: pointer }
  button { transition: background-color .12s, border-color .12s, color .12s }
  button:disabled, select:disabled { opacity: .53; cursor: default }
  button:enabled:hover, select:enabled:hover { color: #ffe2aa; border-color: #c9ab73; background-color: #274448 }
  button:focus-visible, input:focus-visible, select:focus-visible { outline: 2px solid #ffd78b; outline-offset: -2px }
  svg { width: 18px; height: 18px; stroke: currentColor; fill: none; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round }
  .mast {
    padding: 0 calc(var(--gap) * 1.5); min-height: clamp(76px, 11.6vh, 118px);
    display: flex; align-items: center; gap: calc(var(--gap) * 1.5); position: relative; flex: none;
    background: linear-gradient(90deg, #0b1c22ed, #0a1c2266 33%, transparent 57%, #0b181de8 77%);
  }
  .mast::after {
    content: ''; pointer-events: none; position: absolute; inset: auto 0 0; height: 18px; transform: rotate(180deg);
    background: url('/wukong/archive/inlay.svg') 50% -2px/138px auto no-repeat,
      linear-gradient(90deg, #785d39, #e1cc94 50%, #785d39) top/100% 1px no-repeat;
  }
  h1 { font-size: clamp(28px, 2.5vw, 40px); display: flex; align-items: center; gap: 12px; text-shadow: 0 2px 6px #030809b3 }
  h1::before { content: ''; width: 26px; height: 34px; background: url('/wukong/archive/wax.svg') center/contain no-repeat }
  .progress { margin-left: auto; min-width: 145px; color: var(--muted) }
  .progress b { color: var(--paper); margin-left: 10px; font-size: 16px; font-weight: 500 }
  progress { display: block; height: 4px; appearance: none; border: 0; width: 100%; margin-top: 7px }
  progress::-webkit-progress-bar { background-color: #07171e }
  progress::-webkit-progress-value { background: linear-gradient(90deg, #4b998d, var(--jade)) }
  .jump-plan { display:none; color:var(--gold) }
  @container collection (max-width:965px) { .jump-plan { display:block } }
  .refresh { display: flex; align-items: center; gap: 9px; color: #f3dbac; border-color: #a08a5e; background: #242d2b; padding: 8px 15px }
  .panes {
    display: grid; flex: 1; min-height: 0; gap: var(--gap); padding: var(--gap) calc(var(--gap) * 1.5);
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.85fr) minmax(0, .94fr); grid-template-rows: minmax(0,1fr);
  }
  section {
    background: var(--tt-grain, url('/wukong/archive/grain.svg') 0 0/94px 94px repeat),
      linear-gradient(125deg,#20343d,#13252e 55%,#0f1f28);
    border: 1px solid #50626a; border-radius: 4px; box-shadow: inset 0 1px #e6debb28, 0 4px 10px #0005;
    min-width: 0; display: flex; flex-direction: column; overflow: auto; overflow-wrap: anywhere;
  }
  .line, .target, .mastery, .need {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
  }
  .line { padding: 0 var(--gap); border-bottom: 1px solid var(--rule); min-height: 56px; flex: none }
  h2 small { display: inline-block; font: 14px "Segoe UI", Arial, sans-serif; color: var(--gold); margin-left: 5px }
  .subtle, .jump, .kinds button, .record { background: transparent; border: 0; padding: 0; border-radius: 0 }
  .subtle { color: var(--muted); font-size: 13px; padding: 6px; margin-right: -6px }
  .filters { padding: 14px var(--gap) 6px; display: grid; gap: 8px }
  .selects { display: grid; grid-template-columns: 1fr 1fr; gap: 8px }
  .search { display: flex; align-items: center; position: relative }
  .search svg { position: absolute; left: 10px; color: var(--muted); pointer-events: none }
  input { width: 100%; padding-left: 36px }
  input::placeholder { color: #a0b2b8 }
  select { font-size: 13px; padding: 8px 6px; width: 100% }
  .kinds { display: flex; flex: none; justify-content: space-between; gap: 5px; padding: 0 var(--gap); border-bottom: 1px solid var(--rule) }
  .ordering {padding:0 var(--gap) 8px; min-width:0}
  .ordering select {width:100%; min-width:0}
  .farm-link {align-self:start;justify-self:start;max-width:100%;margin-top:3px;padding:4px 8px;line-height:1.2;font-size:12px;color:var(--gold);border:1px solid #a48b5380;border-radius:3px;background:#1a2a2a}
  .farm-link:hover {border-color:var(--gold)}
  .acquire {display:block;overflow-wrap:anywhere;line-height:1.35}
  .selects.craft-filter { grid-template-columns: 1fr }
  .kinds button { flex: 1; padding: 9px 2px; font-size: clamp(12px, .99vw, 14px); color: var(--muted); border-bottom: 2px solid transparent }
  .kinds button[aria-pressed=true] { border-color: var(--gold); color: var(--gold) }
  .shelf, .ingredients, .plan-body { overflow: auto; min-height: 100px; flex: 1 }
  .record {
    display: flex; align-items: center; width: 100%; min-height: clamp(56px, 7.6vh, 76px);
    padding: 9px var(--gap); gap: 12px; text-align: left; border-bottom: 1px solid var(--rule);
  }
  .record[aria-pressed=true] {
    color: #ffe2ad; box-shadow: inset 3px 0 var(--jade), inset 0 1px #a2976466, inset 0 -1px #a2976477;
    background: linear-gradient(100deg, #215752, #193c41);
  }
  .tile { display: grid; place-items: center; flex: 0 0 48px; height: 48px; background: #0a1e26; border: 1px solid #50656a; border-radius: 2px }
  .record[aria-pressed=true] .tile { border-color: #b49b6a }
  .title { font-size: 14px; font-weight: 500; overflow-wrap: anywhere }
  .title small { margin-top: 3px; font-weight: 400 }
  .qty { margin-left: auto; color: #d3dddb; font-size: 13px; white-space: nowrap }
  .more { margin: 12px auto; display: block }
  .notice { margin: auto; padding: 22px; color: var(--muted); text-align: center }
  .glyph {
    display: block; width: 21px; height: 21px; flex: none;
    mask: var(--shape) center/contain no-repeat; background: var(--accent, #e6c690);
    --shape: url('/wukong/game-guide-v2/v13.svg');
  }
  .glyph[data-symbol="frame"] { --shape: url('/wukong/game-guide-v2/v8.svg') }
  .glyph[data-symbol="melee"] { --shape: url('/wukong/game-guide-v2/v5.svg') }
  .glyph[data-symbol="blueprint"] { --shape: url('/wukong/game-guide-v2/v14.svg'); --accent: #a7d6fa }
  .glyph[data-symbol="part"] { --shape: url('/wukong/game-guide-v2/v9.svg'); --accent: #d8cdb5 }
  .glyph[data-symbol="resource"] { --shape: url('/wukong/game-guide-v2/v11.svg'); --accent: var(--jade) }
  .art { display: block; width: 100%; height: 100%; object-fit: contain; filter: drop-shadow(0 3px 3px #01090bed); min-width: 0 }
  .art:global([hidden]), .art:not([hidden]) + .glyph { display: none }
  .tile, .preview, .part-art { display: grid; place-items: center; grid-template: minmax(0,1fr) / minmax(0,1fr) }
  .tile { background: radial-gradient(ellipse at 50% 70%,#35545b,#0d2028); border-color: #70888663 }
  .preview { width: 39px; height: 39px; flex:none }
  .panes .details { border-color:#a28b59; box-shadow:inset 0 0 0 2px #151e20, 0 6px 18px #0008 }
  .hero {
    position: relative; display:grid; grid-template-columns: 43% 57%; align-items:center;
    padding:0; min-height:clamp(170px,30vh,330px); flex:none; overflow:hidden;
    border-bottom:1px solid #aa926680; isolation:isolate;
    background:url('/wukong/archive/diadem.svg') top center/116px auto no-repeat,
      url('/wukong/archive/grain.svg') 0 0/90px,
      radial-gradient(ellipse 52% 100% at 72% 54%,#52716b99,#1d4346a3 51%,transparent 93%),
      linear-gradient(118deg,#11262c 10%,#102028 60%,#0b171d);
  }
  .hero::after { content:'';position:absolute;inset:auto 0 0;height:1px;background:linear-gradient(90deg,transparent,#f5d490,transparent) }
  .seal { position:relative;display:grid;place-items:center;grid-area:1/2; height:100%;isolation:isolate }
  .dial { position:absolute;height:82%;aspect-ratio:1;border:1px solid #c7b58166;border-radius:50%;
    box-shadow:0 0 0 4px #0e292c88,0 0 0 5px #bdae7952,inset 0 0 25px #0a161c88;z-index:-1 }
  .dial::before,.dial::after {content:'';position:absolute;border-radius:50%}
  .dial::before {inset:7%;border:1px dashed #e2dba253;box-shadow:0 0 0 12px #0c202222}
  .dial::after {inset:-1px;background:repeating-conic-gradient(#dbcd9499 0deg 1deg,transparent 1deg 10deg); mask:radial-gradient(closest-side,transparent 93%,black 94%)}
  .seal .art {position:absolute;width:100%;height:100%;object-fit:contain;filter:drop-shadow(0 14px 7px #030c10bb) drop-shadow(0 1px 3px #0006)}
  .seal .glyph {width:27%;height:auto;aspect-ratio:1}
  .hero > div:last-child { grid-area:1/1; padding:24px 0 18px clamp(14px,1.65vw,30px);position:relative }
  .hero small {color:var(--gold);letter-spacing:.13em;text-transform:uppercase;font-size:11px}
  .hero h2 {font-size:clamp(26px,2.4vw,40px);color:#fff0cb; margin:9px 0 14px;line-height:1.04;text-shadow:0 2px 6px #0008}
  .hero span {display:block;font-size:13px;margin-top:3px}
  .mastery { background: #08182070; border-bottom: 1px solid var(--rule); padding: 12px var(--gap) }
  .mastery b { display: block; font-size: 17px; margin: 2px 0; font-weight: 500 }
  .mastery label { font-size: 12px; flex: 0 0 44%; min-width: min(151px, 52%); color: var(--muted) }
  .mastery select { margin-top: 4px; color: var(--paper) }
  .recipe-title { min-height: 48px; border-bottom:0 }
  .ingredients, .plan-body { padding:0 var(--gap) }
  .ingredients {container-type:inline-size;display:flex;flex-direction:column;padding-bottom:12px}
  .stock-note {color:#ebc58e;margin:0 0 10px;font-size:13px;line-height:1.35}
  .tree {padding:0;margin:0;display:grid;list-style:none;gap:clamp(6px,1.65cqi,12px);
    grid-template-columns:repeat(var(--count),minmax(0,1fr));flex:1}
  .tree > li {display:flex;min-width:0}
  .piece {
    --tone: #e4c384;
    position:relative;isolation:isolate;display:flex;flex:1;flex-direction:column;align-items:center;
    min-width:0;gap:6px;padding:8px 4px 11px;text-align:center;justify-content:center;
    border:1px solid color-mix(in srgb,var(--tone) 42%,#112327);border-radius:4px;
    background:radial-gradient(ellipse 100% 70% at 50% 23%,color-mix(in srgb,var(--tone) 13%,transparent),transparent),
      linear-gradient(#1b3135 0%,#10232b 66%,#08181d);
    box-shadow:inset 0 1px 0 #f6f0c621,inset 0 -3px 8px #0004,0 3px 4px #0003;
  }
  .piece.ready {--tone:#88e0bf}
  .piece.missing {--tone:#ffa684;background:radial-gradient(ellipse at 50% 29%,#74483966,transparent 68%),linear-gradient(#322d2a,#1e2022)}
  .piece.uncertain {--tone:#b4c6ca}
  .piece::after {content:'';position:absolute;bottom:0;left:15%;right:15%;height:1px;background:linear-gradient(90deg,transparent,var(--tone),transparent)}
  .part-art {position:relative;width:100%;height:clamp(58px,13vh,148px);max-width:155px}
  .blueprint .art {filter:brightness(2) drop-shadow(0 0 3px #79e7ff55)}
  .blueprint {background:radial-gradient(closest-side,#255275a6,transparent)}
  .part-art::before {content:'';position:absolute;height:78%;aspect-ratio:1;border:1px solid #baa46635;border-radius:50%;z-index:-1}
  .part-name {display:grid;place-items:center;min-height:2.45em;font-size:13px;font-weight:600;line-height:1.2;color:#f6ead1}
  .stock {color:var(--tone);font-weight:600;font-size:13px;display:flex;gap:5px;align-items:center;justify-content:center;flex-wrap:wrap}
  .stock span {font:600 14px 'Segoe UI',sans-serif}
  .tree:has(>li:nth-child(5)) > li > .piece .part-name {min-height:3.6em}
  .piece small {color:var(--gold)}
  .nested {margin-left:8px}
  .tree .expanded {grid-column:1/-1;display:grid;grid-template-columns:minmax(95px,23%) minmax(0,1fr);align-content:start}
  .tree .nested {grid-template-columns:repeat(auto-fit,minmax(min(100%,95px),1fr))}
  .nested .expanded {grid-template-columns:1fr;gap:8px}
  @container (max-width:525px) {
    .part-name,.stock {font-size:12px}
  }
  @container (max-width:438px) {
    .tree:has(>li:nth-child(5)) {grid-template-columns:repeat(3,minmax(0,1fr))}
  }
  @container (max-width:355px) { .tree {grid-template-columns:repeat(2,minmax(0,1fr))} }
  .covered { color: var(--jade) }
  .warning, .short { color: #ffaa86 }
  .warning { padding: 4px 12px; font-size: 13px }
  .sum, .craft { background: #0b1c24a8; border-top: 1px solid #a68c5d77; padding: var(--gap) }
  .totals { display: grid; grid-template-columns: 1fr 1fr; margin: 14px 0 }
  .totals span { display: flex; flex-direction: column; gap: 2px; color: var(--muted); font-size: 12px }
  .totals span + span { padding-left: 13px; border-left: 1px solid var(--rule) }
  .totals b { color: #ffebbf; font: 500 clamp(18px, 1.52vw, 24px)/1.2 "Segoe UI", Arial, sans-serif }
  .craft {display:grid;grid-template-columns:1.1fr 1fr;align-items:center;gap:12px;flex:none}
  .craft .totals {margin:0}
  .craft small {grid-column:1/-1}
  .gold {
    position:relative;isolation:isolate;display:flex;align-items:center;justify-content:center;gap:9px;
    width:100%;min-height:46px;color:#ffe4a9;letter-spacing:.014em;font-size:14px;font-weight:600;
    background:url('/wukong/archive/grain.svg') 0 0/80px,linear-gradient(115deg,#212924,#51422c 47%,#353123 76%,#182522);
    border:1px solid #b5985d;border-radius:3px;box-shadow:inset 0 1px #fff3ce6b,inset 0 -3px 4px #070d0cb3,0 3px 5px #0005;text-shadow:0 1px 3px #100d06;
  }
  .gold::before {content:'';width:8px;height:8px;transform:rotate(45deg);border:1px solid #e8c178;background:#65b8a7;box-shadow:inset 0 0 0 2px #203436,0 0 7px #ffdc883b}
  .gold::after {content:'';position:absolute;inset:3px;border:1px solid #bfa06455;pointer-events:none}
  .gold:enabled:hover {color:#fff6e3;filter:brightness(1.22)}
  .gold:active {transform:translateY(1px)}
  .panes .plan {align-self:start;max-height:100%;border-color:#71674f99}
  .plan-empty {padding:36px 20px 30px;background:url('/wukong/archive/diadem.svg') top center/110px auto no-repeat}
  .plan-empty p {font-size:13px;line-height:1.55}
  .unverified {padding:12px 0;font-size:13px;color:var(--muted)}
  .unverified summary {cursor:pointer}
  .target { min-height: 62px; padding: 10px 0; border-bottom: 1px solid var(--rule) }
  .jump { display: flex; align-items: center; gap: 6px; min-height: 34px; font-size: 14px; text-align: left; overflow-wrap: anywhere }
  .jump .preview {width:32px;height:32px}
  .stepper { display: flex; align-items: center; border: 1px solid #53656a; border-radius: 2px; background: #091a21 }
  .stepper button { width: 31px; border: 0; padding: 4px; font-size: 18px; color: var(--gold) }
  .stepper b { text-align: center; min-width: 32px; font-weight: 500; padding: 0 4px }
  .divider { height: 28px; margin: 10px 0; background: url('/wukong/archive/flow.svg') center/55px auto no-repeat, linear-gradient(90deg,transparent,#9f8659 38%, transparent 40% 60%,#9f8659 62%,transparent) center/100% 1px no-repeat }
  .shortage {padding:10px;border:1px solid #d88e6659;border-radius:4px;background:linear-gradient(108deg,#52322f80,#211d1e4d)}
  .shortages { display: grid; gap: 10px; padding: var(--gap) 0 }
  .shortage progress { margin: 7px 0 }
  .need b { margin-left:auto; font-size: 16px; font-weight: 500; white-space: nowrap }
  .shared { margin-top: 10px; padding-left: 10px; border-left: 1px solid #aa946e }
  .shared small { line-height: 1.65 }
  .shared small:first-child { color: var(--gold) }
  .shared span { color: var(--paper); margin-left: 6px }
  @container collection (max-width: 1160px) {
    .panes { padding: 12px; gap: 10px; grid-template-columns: minmax(0,1fr) minmax(0,1.78fr) minmax(0,.96fr) }
    .line, .mastery, .ingredients, .plan-body, .record, .kinds, .filters { padding-inline: 11px }
    .record, .piece { gap: 7px }
    .line h2 {font-size:20px}
    .craft {grid-template-columns:1fr 1fr;gap:8px}
    .gold {font-size:13px}
    .kinds button { padding-inline: 0; font-size: 12px }
    .tile { flex-basis: 31px; height: 31px }
    .title, .jump { font-size: 14px }
    .piece { font-size: 13px }
    .stepper button, .stepper b { min-width: 26px; width: auto }
  }
  @media (max-height: 770px) {
    .mast { min-height: 70px }
    .hero {min-height:clamp(132px,22vh,170px)}
    .hero h2 {font-size:25px;margin:6px 0 8px}
    .part-art {height:clamp(48px,11vh,82px)}
    .piece {gap:4px}
    .stock-note {margin:0 0 6px;font-size:12px}
    .line { min-height: 42px }
    .mastery, .craft, .sum, .record { padding-block: 8px }
    .totals { margin: 8px 0 }
    .gold { min-height: 34px }
    .piece { min-height: 27px; padding-block: 3px }
    .ingredients { min-height: 100px }
    .target { min-height: 55px }
    .divider { margin-block: 3px }
    .shortages { gap: 10px; padding-block: 10px }
    .shared { margin-top: 6px }
    .shared small { line-height: 1.4 }
  }
  @container collection (min-width: 760px) and (max-width: 965px) {
    .panes { grid-template-columns: minmax(0, .65fr) minmax(0, 1fr); grid-template-rows: max(540px, 75vh) auto; flex: auto }
    .panes .plan { grid-column: 1 / -1; display: grid; grid-template-columns: 1fr .65fr; overflow: visible }
    .plan .line { grid-column: 1 / -1 }
    .plan-body { overflow: visible; padding-bottom: 12px }
    .sum { border: 0; border-left: 1px solid var(--rule) }
  }
  @container collection (width < 760px) {
    .mast { padding: 16px; gap: 10px; flex-wrap: wrap }
    .panes { display: flex; flex-direction: column; overflow: visible; flex: auto }
    .library { max-height: 440px; flex: none }
    .details, .plan { flex: none; overflow: visible }
    .plan-body, .ingredients { flex: auto; overflow: visible; min-height: 0 }
    .record { min-height: 55px }
  }
  @container collection (max-width: 620px) {
    h1 { width: 100%; font-size: 25px }
    .progress { margin: 0 auto 0 0 }
    .refresh { font-size: 13px; padding: 6px }
    .hero h2 { font-size: 23px }
    .hero { min-height: 120px }
    .mast { background-image: linear-gradient(90deg, #0b1c22ed, #0a1c228a 77%) }
    .library { max-height: 354px }
    .totals b { font-size: 17px }
  }
</style>
