<script>
  import { onMount, untrack } from 'svelte';
  import { call, preferences, warmPlanningCatalog } from '../planning-bridge.mjs';
  import FarmRoutes from './FarmRoutes.svelte';
  import { farmWorldKey } from './planner.mjs';

  import { addBuildGoals, indexIds, resolveId, resolveTargets } from '../build-completeness/model.mjs';
  let { inventoryRevision, world, initialId = '', initialMethod = '', craftQuantity = null, onback } = $props();
  let data = $state.raw(null), warning = $state(''), error = $state(''), busy = $state(false);
  let refresh = $state(0), serial = 0, pending = false, running = false, active = false;
  const ids = $derived(indexIds(data?.items ?? []));
  const worldKey = $derived(farmWorldKey(world));
  let attempted=false;
  let storage;
  try { storage = window.localStorage; } catch { /* read-only profile */ }
  const wishes = preferences(storage, 'tenno.farm.targets.v1',
    row => typeof row?.id === 'string' && row.id && Number.isInteger(row.quantity) && row.quantity >= 1 && row.quantity <= 999999999,
    text => warning = text);

  async function load() {
    pending = true;
    if (running) return;
    running = busy = true;
    try {
      while (active && pending) {
        pending = false;
        const id = serial;
        try {
          const chunks = [];
          let cursor = null;
          do {
            const page = await call('farm_snapshot', cursor ? { cursor } : {});
            if (!active || id !== serial) break;
            chunks.push(page.text);
            cursor = page.cursor;
          } while (cursor);
          if (active && id === serial) {
            const routes = JSON.parse(chunks.join(''));
            try { await addBuildGoals(routes, initialId ? [...wishes.values,{id:initialId}] : wishes.values); }
            catch { routes.warnings.push('Не удалось загрузить данные о целях из билдов.'); }
            if (!active || id !== serial) continue;
            data = routes;
            error = '';
            if(routes.catalog_incomplete && !attempted) {
              attempted=true;
              warmPlanningCatalog().then(result=>{
                if(active && result.count)refresh++;
              }).catch(e=>{if(active)warning=e.message;});
            }
          }
        } catch (e) {
          if (active && id === serial) { data = null; error = e?.message || 'Нет данных от приложения.'; }
        }
      }
    } finally { running = busy = false; }
  }

  onMount(() => window.tenno.onBackend(event => {
    if (event.event === 'relic_tables_changed') refresh++;
  }));

  $effect(() => {
    void inventoryRevision; void worldKey; void refresh;
    serial++; active = true;
    untrack(load);
    return () => { active = false; serial++; };
  });
</script>

<div class="farm-host">
  {#if onback}<div class="craft-return"><button type="button" onclick={onback}>← Вернуться к крафту</button></div>{/if}
  {#if warning}<p role="status">{warning}</p>{/if}
  {#if error}
    <p role="alert">{error} <button onclick={() => refresh++}>Повторить</button></p>
  {:else if data}
    {@const requested = resolveId(initialId, ids)}
    {#if initialId && !data.items.some(row=>row.id===requested)}
      <p role="status">Предмет не найден в текущем каталоге маршрутов. Другой предмет не выбран.</p>
    {:else}
      <FarmRoutes {data} {initialMethod} initialId={requested} {craftQuantity} initialTargets={resolveTargets(wishes.values, ids)} ontargets={wishes.save}/>
    {/if}
  {:else if busy}
    <p role="status">Собираю маршруты из локального кэша…</p>
  {/if}
</div>

<style>
  .craft-return {flex:none;margin:0 0 6px}
  .craft-return button {font:inherit;font-size:13px;color:var(--tt-gold);background:none;border:0;padding:4px 2px}
  .craft-return button:hover {text-decoration:underline}
  .farm-host { min-width:0; height:calc(100vh - var(--tt-mast, 70px) - 83px); min-height:470px; display:flex; flex-direction:column; }
  .farm-host :global(.farm-routes) {flex:1; --farm-background:transparent; }
  .farm-host :global(.mast) {min-height:44px; padding:0 12px 8px; background:none}
  .farm-host :global(.mast h1) {font-size:clamp(20px,2vw,27px)}
  .farm-host :global(.mast::after), .farm-host :global(.mast h1::before) {display:none}
  .farm-host :global(.panes) {padding:8px 0}
  .farm-host>p {color:var(--tt-gold);margin:4px 0 8px}
  .farm-host>p button {color:var(--tt-paper);border:1px solid #968359;background:#12292b;padding:5px 12px}
  :global(.workspace:has(.farm-host)>footer) {display:none}
</style>
