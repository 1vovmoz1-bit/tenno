<script module>
  import {SvelteMap} from 'svelte/reactivity';
  // Tab navigation may unmount this editor while a confirmed request is in flight.
  const unresolvedWrites = new SvelteMap();
  let writing = $state(false);
</script>

{#snippet externalLink()}
  <svg class="external-link" viewBox="0 0 16 16" aria-hidden="true">
    <path d="M7 3H3v10h10V9M8 8l6-6M9 2h5v5"/>
  </svg>
{/snippet}

<script>
  import {onMount, tick, untrack} from 'svelte';
  import MarketHistory from './MarketHistory.svelte';
  import {nextBuyer, orderIssue, quoteIsFresh, variantFields, variantText} from './market-terminal.mjs';

  let {state: session, busy = '', historyMode = false, focusSearch = false, initialTarget = null, onresult} = $props();
  const pageSize = 32;
  const number = new Intl.NumberFormat('ru-RU', {maximumFractionDigits:2});
  const date = new Intl.DateTimeFormat('ru-RU', {day:'2-digit', month:'2-digit', hour:'2-digit', minute:'2-digit'});
  const sides = [{key:'sellers', label:'Продавцы'}, {key:'buyers', label:'Покупатели'}];
  const playerStatus = {online:'Онлайн', ingame:'В игре', in_game:'В игре', offline:'Не в сети'};
  let query = $state(''), category = $state('all'), categories = $state([]);
  let rows = $state([]), total = $state(null), offset = $state(0), searching = $state(false);
  let searchError = $state(''), catalogStale = $state(false);
  let selected = $state(null), book = $state(null), loading = $state(false), bookError = $state('');
  let variant = $state({}), side = $state('buy'), price = $state(), quantity = $state(1), perTrade = $state(1);
  let stockChanged = $state(false), stockEpoch = 0;
  let preview = $state(null), action = $state(''), feedback = $state(''), problem = $state(false);
  let now = $state(Date.now());
  let reviewPanel = $state(null), reviewButton = $state(null), searchInput;
  let searchGeneration = 0, bookGeneration = 0, revision = 0, debounce, mounted = false, accountSeen;
  let item = $derived(book?.item ?? selected);
  let fields = $derived(variantFields(item));
  let fresh = $derived(quoteIsFresh(book, now));
  let buyer = $derived(side === 'sell' && book && !loading && !bookError && !stockChanged
    ? nextBuyer(book, variant, now) : null);
  let locked = $derived(writing);
  let account = $derived(session?.connected ? String(session.username || '@') : '');
  let uncertain = $derived(unresolvedWrites.has(account));
  let unitPrice = $derived(Number.isSafeInteger(price) && price > 0 && perTrade > 0 ? price / perTrade : null);
  let totalPrice = $derived(unitPrice !== null && Number.isSafeInteger(quantity) && quantity > 0 && quantity % perTrade === 0
    ? price * (quantity / perTrade) : null);
  let reason = $derived.by(() => {
    if (!account) return 'Для публикации войди в аккаунт WFM.';
    if (uncertain) return 'Сверь ордера на WFM и обнови предложения перед новой публикацией.';
    if (loading) return side === 'sell' ? 'Проверяем предложения и доступный остаток…' : 'Проверяем предложения…';
    if (!book || bookError) return 'Для проверки ордера обнови предложения.';
    if (side === 'sell' && stockChanged) return 'Остаток мог измениться. Обнови предложения.';
    if (searching) return 'Обновляем каталог WFM…';
    if (catalogStale) return 'Обнови каталог WFM для публикации.';
    if (!fresh || item?.stale !== false) return 'Для публикации обнови данные предмета и предложения.';
    return orderIssue({item, fields, variant, side, price, quantity, perTrade, available:book.available, stockReason:book.stock_reason});
  });

  const format = value => Number.isFinite(value) ? number.format(value) : '—';
  const stamp = seconds => Number.isFinite(seconds) && seconds > 0 ? date.format(seconds * 1000) : 'время неизвестно';
  const categoryName = id => categories.find(c => c.id === id)?.name || 'Каталог WFM';
  const picture = key => typeof key === 'string' && key.startsWith('wfm/') && !key.includes('..') &&
    /^[\w./-]+\.(?:png|webp|jpe?g)$/i.test(key) ? 'tenno-image://asset/item?key=' + encodeURIComponent(key) : '';
  const itemLink = row => /^[\w-]{1,128}$/.test(row?.slug || '') ? 'https://warframe.market/items/' + encodeURIComponent(row.slug) : '';
  const playerLink = row => /^[\w-]{1,128}$/.test(row?.slug || '') ? 'https://warframe.market/profile/' + encodeURIComponent(row.slug) : '';
  const errorText = error => String(error?.message || error).slice(0, 360);

  async function call(command, args) {
    if (!window.tenno?.call) throw new Error('Терминал WFM доступен в настольном приложении.');
    const reply = await window.tenno.call(command, args);
    if (!reply?.ok || !reply.data) throw new Error(reply?.error || 'Нет ответа WFM.');
    return reply.data;
  }
  function edit() {
    revision++;
    preview = null;
    if (!uncertain) { feedback = ''; problem = false; }
  }
  async function cancelReview() {
    edit(); await tick();
    reviewButton?.focus({preventScroll:true});
  }
  function resetItem() {
    bookGeneration++;
    selected = null; book = null; bookError = ''; loading = false;
    variant = {}; price = undefined; quantity = 1; perTrade = 1; edit();
  }
  function searchPage(nextOffset = 0, {wait = false, force = false} = {}) {
    clearTimeout(debounce);
    const generation = ++searchGeneration;
    searchError = ''; searching = true;
    const args = {query:query.trim(), category, offset:nextOffset, limit:pageSize, force};
    async function run() {
      try {
        const data = await call('market_search', args);
        if (generation !== searchGeneration) return;
        if (data.offset > 0 && data.offset >= data.total) {
          searchPage(Math.max(0, Math.floor((data.total - 1) / pageSize) * pageSize));
          return;
        }
        rows = data.items; total = data.total; offset = data.offset;
        categories = data.categories; catalogStale = data.stale === true;
      } catch (e) {
        if (generation !== searchGeneration) return;
        searchError = errorText(e); catalogStale = true;
      } finally { if (generation === searchGeneration) searching = false; }
    }
    if (wait) debounce = setTimeout(run, 220);
    else void run();
  }
  function changeSearch(wait) {
    resetItem(); rows = []; total = null; offset = 0;
    searchPage(0, {wait});
  }
  function openWatch(row) {
    resetItem();
    selected = {item_id:row.item_id, name:row.name};
    variant = {...row.variant};
  }
  function pick(row) {
    if (locked || row.item_id === selected?.item_id) return;
    resetItem(); selected = row;
    void loadBook();
  }
  function changeVariant(key, value) {
    const next = {...variant};
    if (value === '') delete next[key];
    else next[key] = key === 'subtype' ? value : Number(value);
    variant = next; edit();
    void loadBook();
  }
  function changeSide(next) {
    if (side === next) return;
    side = next; edit();
    if (side === 'sell' && account && !loading) void loadBook();
  }
  async function loadBook(force = false, explicit = false) {
    if (!selected || historyMode) return;
    const generation = ++bookGeneration;
    // Explicit recovery after an uncertain write still needs a private order check.
    const includeStock = side === 'sell' || (explicit && uncertain);
    const epoch = stockEpoch;
    const args = {item_id:selected.item_id, ...variant, force, include_stock:includeStock};
    loading = true; bookError = ''; preview = null; revision++;
    try {
      const data = await call('market_book', args);
      if (generation !== bookGeneration) return;
      book = data; selected = data.item; now = Date.now();
      if (includeStock) stockChanged = epoch !== stockEpoch;
      if (!data.item.bulk) perTrade = 1;
      if (explicit && !stockChanged && quoteIsFresh(data) && !data.item.stale && Number.isSafeInteger(data.available)) {
        unresolvedWrites.delete(account); feedback = ''; problem = false;
      }
    } catch (e) {
      if (generation === bookGeneration) { bookError = errorText(e); book = null; }
    } finally {
      if (generation === bookGeneration) {
        loading = false;
        // A switch during a BUY request must wait for the public snapshot.
        if (book && !includeStock && side === 'sell' && account) void loadBook();
      }
    }
  }
  function expired() {
    return Boolean(preview && Date.now() >= preview.deadline);
  }
  async function review() {
    now = Date.now();
    if (busy || action || locked || reason || !quoteIsFresh(book)) return;
    const version = revision, owner = account;
    const args = {action:'create', type:side, item_id:item.item_id, ...variant, platinum:price, quantity, visible:true};
    if (item.bulk) args.per_trade = perTrade;
    feedback = ''; problem = false; action = 'preview';
    try {
      const data = await call('market_preview', args);
      if (!mounted || version !== revision || account !== owner) return;
      if (!data.ticket || !data.summary || !(data.expires_in > 0)) throw new Error('WFM не вернул параметры для подтверждения.');
      preview = {...data, owner, deadline:Date.now() + data.expires_in * 1000};
      await tick();
      reviewPanel?.focus({preventScroll:true});
      reviewPanel?.scrollIntoView({block:'nearest', behavior:'instant'});
    } catch (e) {
      if (version === revision) { problem = true; feedback = errorText(e); }
    } finally { action = ''; }
  }
  async function confirm() {
    const current = preview;
    if (!current || action || locked || busy || reason || !quoteIsFresh(book) || expired() || current.owner !== account) return;
    action = 'confirm'; writing = true; preview = null; feedback = '';
    try {
      const data = await call('market_confirm', {ticket:current.ticket, confirmed:true});
      problem = Boolean(data.uncertain || data.refresh_warning);
      feedback = data.message || data.refresh_warning || (data.uncertain ? 'Статус публикации неизвестен.' : 'Ордер опубликован на WFM.');
      if (data.uncertain) unresolvedWrites.set(current.owner, feedback);
      onresult?.(data);
      if (mounted && !data.uncertain && account === current.owner) { price = undefined; void loadBook(true); }
    } catch (e) {
      problem = true; feedback = errorText(e);
      unresolvedWrites.set(current.owner, feedback);
      onresult?.({uncertain:true, message:feedback});
    } finally { writing = false; action = ''; }
  }

  onMount(() => {
    mounted = true; accountSeen = account;
    if (focusSearch && !historyMode && !initialTarget) searchInput?.focus({preventScroll:true});
    if (initialTarget && !historyMode) {
      // Only select the exact book. Do not copy a price/quantity into an order or start a preview.
      selected={item_id:initialTarget.id,name:initialTarget.name};
      variant=Number.isInteger(initialTarget.rank) ? {rank:initialTarget.rank} : {};
      if(Number.isInteger(initialTarget.charges))variant.charges=initialTarget.charges;
      if(initialTarget.side==='sell')side='sell';
      query=initialTarget.name;
    }
    searchPage();
    const off = window.tenno?.onBackend?.(event => {
      if (!['inventory_changed','orders_changed','game_trade','ready'].includes(event?.event)) return;
      stockEpoch++;
      if (side === 'sell') { stockChanged = true; edit(); }
    });
    return () => { off?.(); mounted = false; searchGeneration++; bookGeneration++; revision++; clearTimeout(debounce); };
  });
  $effect(() => {
    const history = historyMode;
    untrack(() => {
      if (history) {
        bookGeneration++; loading = false; book = null; edit();
      } else if (selected) void loadBook();
    });
  });
  $effect(() => {
    const owner = account;
    if (mounted && owner !== accountSeen) {
      accountSeen = owner;
      untrack(() => { edit(); if (selected) void loadBook(true); });
    }
  });
  $effect(() => {
    const quoteDeadline = book && (book.checked + book.ttl) * 1000;
    const ticketDeadline = preview?.deadline;
    const future = [quoteDeadline, ticketDeadline].filter(t => t > now);
    if (!future.length) return;
    const timer = setTimeout(() => { now = Date.now(); }, Math.max(1, Math.min(...future) - Date.now()));
    return () => clearTimeout(timer);
  });
</script>

<div class="terminal" aria-label="Торговый терминал WFM">
  <aside class="catalog panel-surface" aria-label="Каталог Warframe Market">
    <header class="panel-title">
      <h2><svg aria-hidden="true"><use href="./wukong/archive/navigation.svg#tt-catalog"/></svg>Каталог WFM</h2>
      <button class="icon-action" aria-label="Обновить каталог WFM" title="Обновить каталог WFM" disabled={searching || locked}
        onclick={() => { edit(); searchPage(offset, {force:true}); }}>↻</button>
    </header>
    <div class="catalog-tools">
      <label class="search-field"><svg aria-hidden="true" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="8" cy="8" r="5"/><path d="m12 12 5 5"/></svg>
        <input bind:this={searchInput} aria-label="Поиск по каталогу WFM" placeholder="Название · RU / EN" type="search" maxlength="160" value={query} disabled={locked}
          oninput={e => { query = e.currentTarget.value; changeSearch(true); }}/>
      </label>
      <select aria-label="Категория предметов WFM" value={category} disabled={locked}
        onchange={e => { category = e.currentTarget.value; changeSearch(false); }}>
        <option value="all">Все категории</option>
        {#each categories.filter(c => c.id !== 'all') as c (c.id)}<option value={c.id}>{c.name}</option>{/each}
      </select>
    </div>
    {#if catalogStale && !searchError}<p class="catalog-note warning">Сохранённая копия каталога</p>{/if}
    <div class="catalog-list" aria-label="Результаты поиска WFM" aria-busy={searching}>
      {#if searchError}<p class="catalog-note warning" role="status">{searchError}</p>{/if}
      {#if searching && !rows.length}<p class="catalog-note" role="status">Загружаем каталог…</p>{/if}
      {#each rows as row (row.item_id)}
        <button class="catalog-row" class:chosen={selected?.item_id === row.item_id} aria-pressed={selected?.item_id === row.item_id}
          title={row.name} aria-label={'Выбрать предмет ' + row.name} onclick={() => pick(row)} disabled={locked || searching}>
          <span><strong>{row.name}</strong><small>{row.name_en && row.name_en !== row.name ? row.name_en : categoryName(row.category)}</small></span>
          <span class="arrow" aria-hidden="true">›</span>
        </button>
      {:else}{#if !searching && !searchError}<p class="catalog-note">Предметов не найдено. Проверь название или смени категорию.</p>{/if}{/each}
    </div>
    {#if total !== null}
      <nav class="pager" aria-label="Страницы каталога">
        <span aria-live="polite">{total > 0 ? (offset + 1) + '–' + (offset + rows.length) + ' из ' + format(total) : 'Найдено 0'}</span>
        <button aria-label="Предыдущая страница каталога" disabled={locked || searching || !offset} onclick={() => { resetItem(); searchPage(Math.max(0, offset - pageSize)); }}>‹</button>
        <button aria-label="Следующая страница каталога" disabled={locked || searching || offset + rows.length >= total} onclick={() => { resetItem(); searchPage(offset + pageSize); }}>›</button>
      </nav>
    {/if}
  </aside>

  <section class="market-detail panel-surface" aria-label={historyMode ? 'Цены и наблюдение' : 'Предложения и новый ордер'}>
    {#if !item && !historyMode}
      <div class="idle">
        <div class="seal" aria-hidden="true"><svg><use href="./wukong/archive/navigation.svg#tt-orders"/></svg></div>
        <h2>Выбери предмет в каталоге</h2>
        <p>Открой предложения продавцов и покупателей или выставь свой ордер.</p>
      </div>
    {:else if item}
      <header class="item-head">
        <div class="item-identity">
          <div class="item-art" aria-hidden="true">
            {#key item.image}{#if picture(item.image)}<img src={picture(item.image)} alt="" onerror={e => { e.currentTarget.hidden = true; }}/>{/if}{/key}
          </div>
          <div class="item-names"><small>Паспорт предмета · {categoryName(item.category)}</small><h2>{item.name}</h2>
            {#if item.name_en && item.name_en !== item.name}<p>{item.name_en}</p>{/if}
          </div>
        </div>
        {#if itemLink(item)}<a class="item-link" href={itemLink(item)} target="_blank" rel="noopener noreferrer">На WFM {@render externalLink()}</a>{/if}
      </header>
      {#if fields.length}
        <div class="variants" role="group" aria-label="Ранг и вариант предмета">
          {#each fields as f (f.key)}
            <label>{f.label}<select aria-label={f.label} value={variant[f.key] ?? ''} disabled={locked} onchange={e => changeVariant(f.key, e.currentTarget.value)}>
              <option value="">Все</option>{#each f.options as option (option)}<option value={option}>{f.key === 'subtype' ? variantText({subtype:option}, item.subtype_labels) : option}</option>{/each}
            </select></label>
          {/each}
        </div>
      {/if}
    {/if}
    {#if historyMode}
      {#key JSON.stringify([selected?.item_id, variant, account])}
        <MarketHistory {call} {account} {variant} itemId={selected?.item_id} {openWatch}
          onitem={row => selected = row}/>
      {/key}
    {:else if item}
      <section class="market-book" aria-label="Предложения WFM">
        <div class="book-head">
          <h3>Предложения</h3>
          {#if book && !loading}<small class:warning={!fresh}>{fresh ? 'Проверено' : 'Устарело'} {stamp(book.checked)}</small>{/if}
          <button class="text-action" aria-label="Обновить предложения WFM" disabled={loading || locked} onclick={() => loadBook(true, true)}>↻ Обновить</button>
        </div>
        {#if loading}
          <p class="book-note" role="status">Загружаем предложения WFM…</p>
        {:else if bookError}
          <p class="book-note warning" role="status">{bookError}</p>
        {:else if book}
          {#if book.stale || item.stale}<p class="book-note warning">WFM не подтвердил свежие данные. Показана сохранённая копия.</p>{/if}
          <div class="book-grid">
            {#each sides as list (list.key)}
              {@const offers = book[list.key] ?? []}
              {@const count = list.key === 'sellers' ? book.sell_total : book.buy_total}
              <section class="quote-side" class:buyers={list.key === 'buyers'} aria-label={list.label}>
                <div class="quote-head"><h4>{list.label} <span title="Видимые объявления WFM">{count ?? offers.length}</span></h4><small>Пл. / шт.</small></div>
                <div class="quotes" role="region" aria-label={'Список предложений · ' + list.label}>
                  {#each offers as offer (offer)}
                    {@const variantLabel = variantText(offer, item.subtype_labels)}
                    <div class="quote">
                      <div class="who">
                        {#if playerLink(offer)}<a href={playerLink(offer)} target="_blank" rel="noopener noreferrer" title={'Профиль WFM · ' + offer.name}>{offer.name}</a>
                        {:else}<b>{offer.name}</b>{/if}
                        <small><span class="presence" class:online={offer.status === 'online'} class:ingame={['ingame','in_game'].includes(offer.status)}></span>{playerStatus[offer.status] ?? 'Статус неизвестен'} · {format(offer.quantity)} шт.</small>
                        {#if variantLabel}<small class="quote-variant">{variantLabel}</small>{/if}
                      </div>
                      <div class="ask"><b>{format(offer.unit_price)}</b>
                        {#if offer.per_trade > 1}<small>{format(offer.platinum)} за {offer.per_trade} шт.</small>{/if}
                        <small class="quote-stamp" title="Изменение объявления">{stamp(offer.updated_at)}</small>
                      </div>
                    </div>
                  {:else}<p class="no-quotes">Нет объявлений для выбранного варианта.</p>{/each}
                </div>
                {#if count > offers.length}<small class="quote-limit">Показано {offers.length} из {format(count)}</small>{/if}
              </section>
            {/each}
          </div>
        {/if}
      </section>

      <section class="composer" aria-label="Создание ордера WFM">
        <div class="composer-head"><h3>Новый ордер</h3><div class="side-switch" role="group" aria-label="Тип нового ордера">
          {#each [['buy','Покупка'],['sell','Продажа']] as choice (choice[0])}
            <button aria-pressed={side === choice[0]} disabled={locked} onclick={() => changeSide(choice[0])}>{choice[1]}</button>
          {/each}
        </div></div>
        <div class="fields">
          <label>{perTrade > 1 ? 'Цена за лот, пл.' : 'Цена за шт., пл.'}<input aria-label="Цена ордера в платине" type="number" min="1" max="900000" step="1" inputmode="numeric" placeholder="Цена" bind:value={price} oninput={edit} disabled={locked}/></label>
          <label>Количество, шт.<input aria-label="Количество в новом ордере" type="number" min="1" max="9999" step="1" inputmode="numeric" bind:value={quantity} oninput={edit} disabled={locked}/></label>
          {#if item.bulk}<label>В лоте, шт.<select aria-label="Размер лота" value={perTrade} onchange={e => { perTrade = Number(e.currentTarget.value); edit(); }} disabled={locked}>
            {#each [1,2,3,4,5,6] as n (n)}<option value={n}>{n}</option>{/each}</select></label>{/if}
          <div class="sum"><span>Итого</span><strong>{format(totalPrice)} <small>пл.</small></strong></div>
        </div>
        {#if side === 'sell'}
          <div class="buyer-match" aria-label="Продажа по заявке покупателя">
            <small>ПОКУПАТЕЛЬ ОНЛАЙН · ОДНА СДЕЛКА</small>
            {#if loading}<p>Проверяем предложения и остаток…</p>
            {:else if stockChanged}<p>Остаток мог измениться. Обнови предложения.</p>
            {:else if uncertain}<p>Сначала сверь свои ордера на WFM: результат последнего изменения неизвестен.</p>
            {:else if buyer?.name}
              <p><b>{buyer.units} шт. за {format(buyer.platinum)} пл.</b> · {buyer.name}</p>
              <span>Лучшая цена за штуку среди подходящих заявок. Свободно: {format(book.available)} шт.</span>
            {:else}<p>{buyer?.note || 'Обнови предложения для сверки с остатком.'}</p>
              {#if fresh && book?.item?.stale === false && Number.isSafeInteger(book.available) && book.available > 0}
                <span>Свободно с учётом резервов: {format(book.available)} шт.</span>
              {/if}
            {/if}
          </div>
        {:else}<p class="stock">Для ордера на покупку предмет в инвентаре не требуется.</p>{/if}
        {#if perTrade > 1 && unitPrice !== null}<p class="stock">Цена за единицу <b>{format(unitPrice)} пл.</b></p>{/if}
        {#if feedback || uncertain}<p class="feedback" class:warning={problem || uncertain} role="status">{unresolvedWrites.get(account) || feedback}
          {#if uncertain}<a href={playerLink({slug:session?.username}) || 'https://warframe.market/'} target="_blank" rel="noopener noreferrer">Проверить на WFM {@render externalLink()}</a>{/if}</p>{/if}
        {#if preview && !reason && preview.owner === account && now < preview.deadline}
          <div class="review" bind:this={reviewPanel} tabindex="-1" role="region" aria-label="Проверка ордера перед публикацией">
            <h4>Проверь параметры публикации</h4>
            <p>{preview.summary}</p>
            {#if side === 'sell' && Number.isSafeInteger(preview.available)}<small>Свободно перед публикацией {format(preview.available)} шт.</small>{/if}
            <div class="review-actions"><button class="ux-gold-button" onclick={confirm} disabled={!!busy || !!action}>Подтвердить публикацию</button>
              <button onclick={cancelReview} disabled={locked}>Отмена</button></div>
          </div>
        {:else}
          <div class="review-start">
            <button class="ux-gold-button" bind:this={reviewButton} onclick={review} disabled={!!busy || !!action || locked || !!reason}>
              {action === 'preview' ? 'Проверяем…' : locked ? 'Публикуем…' : 'Проверить ордер'}
            </button>
            {#if reason}<small role="status">{reason}</small>
            {:else if preview && now >= preview.deadline}<small role="status">Срок подтверждения истёк. Проверь ордер ещё раз.</small>{/if}
          </div>
        {/if}
      </section>
    {/if}
  </section>
</div>

<style>
  .external-link {width:14px;height:14px;vertical-align:-2px;margin-left:3px;fill:none;stroke:var(--tt-gold,#e8c17c);stroke-width:1.55;stroke-linecap:round;stroke-linejoin:round}
  .terminal {display:grid;grid-template-columns:clamp(240px,22%,330px) minmax(0,1fr);align-items:start;gap:var(--tt-gap);min-width:0;color:var(--tt-paper);font:13px/1.35 var(--tt-ui)}
  .panel-surface {min-width:0;overflow:hidden;border:1px solid #536365;border-top-color:#918468;border-radius:4px;background:var(--tt-slate);box-shadow:inset 0 1px #e6debb28,0 3px 8px #0005}
  .terminal :is(h2,h3,h4,p){margin:0;padding:0;letter-spacing:normal;text-transform:none}
  .terminal :is(h2,h3) {font:400 22px/1.15 var(--tt-serif)}
  .terminal h4 {font:600 13px/1.3 var(--tt-ui)}
  .terminal :is(input,select) {min-height:32px;min-width:0;width:100%;margin:0;padding:5px 8px;color:var(--tt-paper);background:#0b1b23;border:1px solid #52646b;border-radius:2px;font:13px var(--tt-ui)}
  .terminal button {font:600 12px/1.25 var(--tt-ui);min-height:30px;border:1px solid #53656a;border-radius:2px;background:#1f343b;box-shadow:none;padding:5px 10px}
  .terminal button:disabled {opacity:.48;cursor:default}
  .terminal button:enabled:hover {border-color:var(--tt-bronze);color:var(--tt-gold)}
  .terminal .ux-gold-button:enabled:hover {color:#261b10;filter:brightness(1.05)}
  .terminal a {color:var(--tt-gold);text-underline-offset:3px}
  .catalog {display:flex;flex-direction:column;height:clamp(368px,calc(100dvh - var(--tt-mast) - 154px),760px)}
  .panel-title,.pager,.composer-head,.book-head,.quote-head,.item-head {display:flex;align-items:center;justify-content:space-between;gap:9px}
  .panel-title {padding:10px 12px 4px}
  .panel-title h2 {display:flex;align-items:center;gap:8px}.panel-title svg {width:18px;height:18px;color:var(--tt-bronze)}
  .terminal .icon-action,.terminal .text-action {min-height:26px;padding:2px 6px;border-color:transparent;background:transparent;color:var(--tt-gold);white-space:nowrap}
  .terminal .icon-action {font:21px/1 var(--tt-ui)}
  .catalog-tools {display:grid;gap:6px;padding:7px 12px 12px}.search-field {display:flex;align-items:center;gap:5px;background:#0b1b23;border:1px solid #52646b;border-radius:2px;padding:0 6px}
  .search-field svg {width:16px;height:16px;flex:none;color:var(--tt-bronze)}
  .terminal .search-field input {border:none;background:none;padding:5px 0;min-height:30px}.search-field:focus-within {outline:1px solid var(--tt-gold)}
  .search-field input::placeholder {color:#9eafb5}
  .catalog-list,.quotes {min-height:0;overflow:auto;scrollbar-width:thin;scrollbar-color:#58686a #132129}
  .catalog-list {flex:1;background:#0d2028;border-block:1px solid #47585c}
  .terminal .catalog-row {display:flex;align-items:center;justify-content:space-between;gap:9px;width:100%;min-height:45px;padding:6px 11px;text-align:left;background:transparent;border:0;border-bottom:1px solid #374b50;border-left:3px solid transparent;border-radius:0;color:var(--tt-paper)}
  .terminal .catalog-row:enabled:hover {background:#22383c}
  .terminal .catalog-row.chosen {border-left-color:var(--tt-gold);background:var(--tt-select);color:#ffe0a2}
  .catalog-row>span:first-child,.item-names,.who {min-width:0}.catalog-row strong,.catalog-row small,.who>a,.who>b {display:block;text-overflow:ellipsis;overflow:hidden;white-space:nowrap}
  .catalog-row strong {font:600 13px/1.4 var(--tt-ui)}.catalog-row small,.item-names p,.book-head>small,.stock,.review-start>small,.pager>span,.quote-stamp,.quote-limit {color:var(--tt-muted);font-size:11px}
  .catalog-row small {margin-top:2px;font-weight:400}.catalog-row .arrow {font:20px/1 var(--tt-serif);color:var(--tt-bronze)}
  .pager {justify-content:flex-end;gap:5px;padding:5px 9px}.pager>span {margin-right:auto}.pager button {min-width:26px;min-height:24px;padding:1px 5px;font:19px/1 var(--tt-serif)}
  .terminal .catalog-note,.terminal .book-note,.no-quotes {padding:10px 12px;color:var(--tt-muted);font-size:12px;line-height:1.45}
  .idle {min-height:clamp(368px,calc(100dvh - var(--tt-mast) - 154px),760px);display:flex;flex-direction:column;justify-content:center;align-items:center;gap:8px;text-align:center;padding:20px;background:url('/wukong/archive/diadem.svg') top center/135px auto no-repeat,radial-gradient(ellipse at 50% 40%,#37605b77,transparent 65%),var(--tt-slate)}
  .idle h2 {font-size:clamp(22px,2.1vw,30px)}.idle p {max-width:330px;color:#c3d0cc;font-size:13px}.seal {display:grid;place-items:center;width:92px;height:92px;margin-bottom:5px;background:url('/wukong/archive/aureole.svg') center/contain no-repeat}.seal svg {width:32px;height:32px;color:var(--tt-gold)}
  .item-head {padding:11px 16px;min-height:77px;border-bottom:1px solid #8e8162;background:linear-gradient(103deg,#233e4080,#19303655 57%,#0b1c22aa),var(--tt-slate)}
  .item-identity {display:flex;align-items:center;gap:12px;min-width:0}.item-art {display:grid;place-items:center;flex:none;width:52px;height:52px;background:url('/wukong/archive/aureole.svg') center/contain no-repeat}.item-art img {width:100%;height:100%;object-fit:contain;filter:drop-shadow(0 2px 2px #09151a)}
  .item-names h2 {overflow-wrap:anywhere;font-size:clamp(20px,1.8vw,27px)}.item-names>small {color:var(--tt-gold);font-size:11px}.item-names p {margin-top:3px}.item-link {flex:none;font-size:12px;font-weight:600}
  .variants {display:flex;flex-wrap:wrap;gap:5px 12px;padding:6px 14px;border-bottom:1px solid #4d6061;background:#13272e}
  .variants label {display:flex;align-items:center;gap:5px;color:var(--tt-muted);font-size:11px}.variants select {width:auto;min-width:55px;max-width:150px;min-height:26px;font-size:12px;padding:1px 4px}
  .book-head {justify-content:flex-start;padding:11px 14px 7px}.book-head>button {margin-left:auto}.book-head h3,.composer-head h3 {font-size:20px}
  .book-grid {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px;padding:0 14px 12px}
  .quote-side {min-width:0;border:1px solid #4f625e;border-top:2px solid #81b9a2;border-radius:2px;background:#0f232a}
  .quote-side.buyers {border-top-color:#8cacc6}.quote-head {padding:5px 8px;color:var(--tt-jade);background:#203339}.buyers .quote-head {color:var(--tt-sky)}
  .quote-head h4 {display:flex;align-items:baseline;gap:6px}.quote-head h4 span,.quote-head small {font-size:10px;font-weight:400;color:#beccca}
  .quotes {max-height:clamp(135px,21vh,234px)}.quote {display:flex;justify-content:space-between;align-items:start;gap:7px;padding:6px 8px;border-top:1px solid #35494b}
  .who>b,.who>a {font-size:12px;font-weight:600;color:var(--tt-paper);text-decoration:none}.who>a:hover {text-decoration:underline;color:var(--tt-gold)}
  .who small,.ask small,.quote-limit {display:block;margin-top:2px;font-size:10px;line-height:1.3;color:#b9c9cb}.who .quote-variant {color:#dbcaa9;overflow-wrap:anywhere}
  .presence {display:inline-block;width:6px;height:6px;margin:0 4px 1px 0;border-radius:50%;background:#7d8d94}.presence.online {background:var(--tt-sky)}.presence.ingame {background:var(--tt-jade)}
  .ask {flex:none;text-align:right}.ask>b {font-size:15px;line-height:1;color:#f4d49b}.ask .quote-stamp {color:#a7bac0;font-size:10px}.quote-limit {margin:0;padding:4px 8px;border-top:1px solid #35494b}
  .composer {padding:11px 14px 13px;border-top:1px solid #7d765d;background:linear-gradient(108deg,#293b3cf5,#18292feb)}
  .composer-head {justify-content:flex-start;flex-wrap:wrap;gap:6px 16px}.side-switch {display:flex;background:#0c1e26;border:1px solid #526367;border-radius:2px;overflow:hidden}
  .side-switch button {min-height:26px;margin:0;padding:3px 11px;color:var(--tt-muted);background:transparent;border:0;border-radius:0}.side-switch button[aria-pressed=true] {background:#32545a;color:#fff0c8;box-shadow:inset 0 -2px #d5b37a}
  .fields {display:flex;align-items:end;gap:10px;margin:8px 0 6px}.fields label,.sum {flex:1;min-width:0;color:var(--tt-muted);font:11px/1.3 var(--tt-ui)}.fields input,.fields select {display:block;margin-top:3px}.sum {flex:0 1 24%;text-align:right}
  .sum strong {display:block;min-height:32px;overflow-wrap:anywhere;color:var(--tt-gold);font:400 22px/1.4 var(--tt-serif)}.sum small {font:12px var(--tt-ui)}.stock b {color:var(--tt-paper)}
  .buyer-match {margin:8px 0;padding:7px 10px;border-left:2px solid #729f8a;background:#13292b;color:var(--tt-paper);overflow-wrap:anywhere}
  .buyer-match small {font:600 10px/1.3 var(--tt-ui);letter-spacing:.07em;color:var(--tt-jade)}
  .buyer-match p {margin:2px 0;font:13px/1.4 var(--tt-ui)}.buyer-match b {color:var(--tt-gold)}.buyer-match span {font:11px/1.4 var(--tt-ui);color:var(--tt-muted)}
  .review-start,.review-actions {display:flex;align-items:center;gap:9px;margin-top:8px}.review-start>button,.review-actions>button {min-height:32px;flex:none}.review-start>small {line-height:1.4}
  .review {margin-top:9px;padding:10px 12px;border:1px solid #9a865e;border-left:3px solid var(--tt-bronze);background:#13262b}.review h4 {color:var(--tt-gold)}.review p {margin:5px 0;white-space:pre-line;overflow-wrap:anywhere;color:var(--tt-paper);font-size:13px}.review>small {color:var(--tt-muted)}
  .terminal .feedback {margin:7px 0;color:var(--tt-jade);overflow-wrap:anywhere}.terminal .warning {color:#f5c990}
  @media(max-width:1250px),(max-height:750px) {
    .terminal {grid-template-columns:clamp(210px,23%,270px) minmax(0,1fr);gap:10px}.panel-title h2 {font-size:20px}.panel-title,.item-head {padding-inline:10px}.catalog-tools {padding-inline:9px}.catalog-row strong {font-size:12px}
    .item-head {padding-block:7px;min-height:60px}.item-art {width:40px;height:40px}.book-head,.variants,.composer {padding-inline:10px}.book-grid {padding:0 10px 8px;gap:6px}.quotes {max-height:143px}.item-identity {gap:8px}.quote {padding:5px 6px}.fields {gap:7px}
  }
  @media(max-height:750px) {
    .market-detail:has(.review) .quotes {max-height:99px}
  }
  @media(max-width:860px) {
    .terminal {grid-template-columns:minmax(0,1fr)}.catalog {height:auto;max-height:270px}.catalog-tools {grid-template-columns:minmax(0,2fr) minmax(0,1fr)}.catalog-list {min-height:65px}.idle {min-height:180px}.seal {width:55px;height:55px}
  }
</style>
