<script>
  import {onMount} from 'svelte';
  import CollectionCrafting from './collection-crafting/CollectionCrafting.svelte';
  import {collectionName} from './collection-crafting/labels.mjs';
  import {createCollectionAdapter} from './collection-crafting/adapter.mjs';
  import RelicPlanner from './relic-planner-v2/RelicPlanner.svelte';
  import {relicName} from './relic-planner-v2/planner.mjs';
  import {call, preferences, reserveNeeds} from './planning-bridge.mjs';

  let {collection, onreserved} = $props();
  let warning = $state('');
  let message = $state('');
  let busy = $state(false);
  let checking = $state(false);
  let preview = $state.raw(null);
  let dialog = $state();
  let relics = $state.raw(null);
  let selection = $state('');
  let stock = null;
  let storage;
  try { storage = window.localStorage; } catch { /* read-only profile */ }
  const warn = text => warning = text;
  const targets = preferences(storage, 'tenno.craft.targets.v1',
    t => typeof t?.id === 'string' && Number.isSafeInteger(t.quantity) && t.quantity > 0, warn);
  const wishes = preferences(storage, 'tenno.relic.wanted.v1', id => typeof id === 'string' && !!id, warn);
  const initialTargets = targets.values;
  const adapter = createCollectionAdapter({
    storage, profile:'desktop',
    async readItems() {
      message = '';
      stock = await call('collection_snapshot', {local_only:true});
      if (!stock.items.length || (stock.stale?.length && !stock.items.some(row=>row.recipe)))
        stock = await call('collection_snapshot');
      if (stock.failed?.length || stock.stale?.length) message = 'Справочник неполный. Обнови его во вкладке «Каталог».';
      return stock.items;
    }
  });

  async function review(plan, items) {
    if (busy) return;
    busy = true;
    message = '';
    preview = null;
    checking = true;
    dialog.showModal();
    try {
      const needs = reserveNeeds(plan, items, stock.sales_keys);
      if (!Object.keys(needs).length) throw new Error('В плане нет доступных деталей с подтверждённым совпадением в инвентаре.');
      const offer = await call('craft_reserve_preview', {fingerprint:stock.fingerprint, needs});
      if (!offer.rows.length) throw new Error('Нужные детали уже в резерве.');
      preview = {...offer, rows:offer.rows.map(row => ({...row,name:collectionName(items.get(row.id))}))};
    } catch (error) { message = error.message; }
    finally { busy = false; }
  }

  async function confirm() {
    if (!preview || busy) return;
    busy = true;
    try {
      await call('craft_reserve_confirm', {ticket:preview.ticket, confirmed:true});
      dialog.close();
      onreserved();
    } catch (error) { message = error.message; }
    finally { preview = null; busy = false; }
  }

  let serial = 0;
  let timer;
  async function readRelics() {
    const id = ++serial;
    try {
      const data = await call('relic_snapshot');
      if (id !== serial) return;
      relics = {...data,wanted:wishes.values};
      if (!data.keys[selection]) selection = Object.keys(data.missing)[0] || Object.keys(data.keys)[0] || '';
    } catch (error) { if (id === serial) message = error.message; }
  }

  async function refresh() {
    busy = true;
    message = '';
    try {
      const key = relics?.keys[selection];
      if (key) {
        const payload = await call('relic_contents', {key});
        if (!payload?.rewards?.length) message = 'Не удалось загрузить награды. Попробуй позже.';
      }
      await readRelics();
    } catch (error) { message = error.message; }
    finally { busy = false; }
  }

  onMount(() => {
    if (collection) return;
    readRelics();
    // Coalesce updates from the existing reward-price queue, including other grades.
    const off = window.tenno.onBackend(event => {
      if (event.event !== 'relic_prices' || !relics?.tables.some(t => t.rewards.some(r => r.id === event.value?.slug))) return;
      clearTimeout(timer);
      timer = setTimeout(readRelics, 850);
    });
    return () => { serial++; off(); clearTimeout(timer); };
  });
</script>

<div class="planning-host">
  {#if warning}<p role="status">{warning}</p>{/if}
  {#if message && !checking}<p role="status">{message}</p>{/if}
  {#if collection}
    <CollectionCrafting {adapter} {initialTargets} ontargets={targets.save} onreserve={review}/>
    <dialog bind:this={dialog} aria-labelledby="craft-confirm-title" onclose={()=>{checking=false;message='';preview=null;}}>
      <h2 id="craft-confirm-title">Резерв для крафта</h2>
      {#if preview}
        <p>Увеличить резерв этих деталей в планировщике продаж? Остальные резервы, запасы и ордера сохранятся.</p>
        <div class="changes">
          {#each preview.rows as row}
            <div><span>{row.name}</span><b>{row.before} → {row.after} шт.</b></div>
          {/each}
        </div>
      {:else}
        <p role="status">{message || 'Проверяю детали…'}</p>
      {/if}
      <div class="actions">
        <button disabled={busy} onclick={()=>dialog.close()}>{preview?'Отмена':'Закрыть'}</button>
        {#if preview}<button class="primary" disabled={busy} onclick={confirm}>Подтвердить резерв</button>{/if}
      </div>
    </dialog>
  {:else if relics}
    <RelicPlanner snapshot={relics} onwanted={wishes.save}>
      {#snippet controls()}
        <div class="sources">
          {#if selection}
            <select aria-label="Обновить награды реликвии" bind:value={selection} disabled={busy}>
              {#each Object.keys(relics.keys) as id}
                <option value={id}>{relicName({id})}{relics.missing[id]?' · нет таблицы':''}</option>
              {/each}
            </select>
          {/if}
          <button onclick={refresh} disabled={busy}>{busy?'Обновляю…':selection?'Обновить награды и цены':'Обновить'}</button>
        </div>
      {/snippet}
    </RelicPlanner>
  {:else if message}
    <button onclick={refresh} disabled={busy}>Повторить</button>
  {:else}
    <p role="status">Загружаю реликвии…</p>
  {/if}
</div>

<style>
  .planning-host {min-width:0;color:var(--tt-paper)}
  .planning-host>p {color:var(--tt-gold);margin:0 0 8px}
  .planning-host :global(.collection),.planning-host :global(.rp) {background:transparent}
  .planning-host :global(.collection) {height:calc(100vh - var(--tt-mast) - 78px);min-height:510px}
  .planning-host :global(.mast) {min-height:40px;padding:0 0 10px;background:none;gap:14px}
  .planning-host :global(.mast::after),.planning-host :global(.mast h1::before) {display:none}
  .planning-host :global(.mast h1),:global(.workspace:has(.planning-host)>footer) {display:none}
  .planning-host :global(.progress) {margin:0 auto 0 0;width:clamp(200px,24vw,310px)}
  .planning-host :global(.collection .hero) {padding-top:18px}
  :global(#tenno-archive) .planning-host :global(.rp .detail) {padding:0}
  .planning-host :global(.rp .payout strong) {font-family:Cambria,serif}
  .planning-host :global(.rp .loot.reward) {background:none;border:0;border-bottom:1px solid #6e8b8b33;border-radius:0;font:13px/1.35 var(--tt-ui);color:var(--tt-paper);padding:3px 4px 3px 0;min-height:38px}
  .planning-host :global(.rp .loot.reward:hover) {background:#42736a36}
  .planning-host :global(.rp .hero) {min-height:106px}
  .planning-host :global(.rp .drop-title) {padding:8px 0 2px}
  @container collection (min-width:760px) and (max-width:965px) {
    .planning-host :global(.panes) {grid-template-rows:max(466px,calc(100vh - var(--tt-mast) - 138px)) auto}
    .planning-host :global(.collection .hero) {padding-top:14px}
  }
  .planning-host :global(.panes),.planning-host :global(.rp .body) {padding:0 0 6px}
  .planning-host :global(.panes>section) {background:var(--tt-slate);border-color:#9c865a88}
  .planning-host :global(.balance strong) {font:24px Cambria,serif}
  .sources,.actions {display:flex;align-items:center;gap:8px;justify-content:flex-end}
  .sources select,.sources button {font:13px var(--tt-ui);padding:7px 10px;min-height:34px;background:#10252d;border:1px solid #576764;border-radius:3px;color:var(--tt-paper);width:auto}
  .sources button {color:var(--tt-gold);border-color:#a98c5d}
  .sources button:hover {background:#294240}
  dialog {width:min(490px,90vw);border:1px solid #b59862;border-radius:5px;background:var(--tt-slate),#10212a;color:var(--tt-paper);padding:24px;box-shadow:0 16px 70px #000b}
  dialog::backdrop {background:#050e14bd}
  dialog h2 {margin:0;color:var(--tt-heading);font:24px var(--tt-serif)}
  dialog p {line-height:1.55}
  .changes {max-height:42vh;overflow:auto}
  .changes div {display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-top:1px solid #91adab42}
  .changes b {white-space:nowrap;color:var(--tt-jade)}
  .actions {margin-top:16px}
</style>
