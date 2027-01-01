<script>
  import { onMount } from 'svelte';
  import { call } from '../planning-bridge.mjs';

  let view = $state.raw(null), error = $state(''), saving = $state(false), resetWanted = $state(false);
  let wallet = $state.raw(null), walletOpen = $state(false), walletGeneration = 0;
  async function balances(offset = 0) {
    const id = ++walletGeneration;
    try {
      const page = await call('sessions_events', {action:'balance_page',offset});
      if (id===walletGeneration) wallet=page;
    } catch { if(id===walletGeneration) error='История валют недоступна.'; }
  }
  let generation = 0, queued = false;
  const date = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' });
  const tags = {unknown:'Неизвестно', farm:'Фарм', trade:'Торговля', craft:'Крафт', recorded:'Уже в журнале', other:'Другое'};
  const messages = {
    waiting:'Нужен первый полный снимок инвентаря.', baseline:'Точка отсчёта сохранена. Старые запасы не записаны как добыча.',
    saved:'Сохранённая история. Текущий аккаунт ещё не сверён после запуска.',
    scope_changed:'Не удалось подтвердить, что новый снимок принадлежит прежнему аккаунту. Предыдущая история сохранена. Вернись к прежнему аккаунту и синхронизируй инвентарь либо начни новый отсчёт явно.',
    ready:'Изменения рассчитаны между двумя снимками.', preview:'Неполный снимок: изменения не рассчитаны.',
    unscoped:'Не удалось проверить принадлежность снимка. Сравнение пропущено.',
    undated:'В снимке нет подтверждённого времени синхронизации.',
    older:'Время снимка не новее сохранённого. Повторный прирост не записан.',
    error:'История изменений недоступна. Синхронизация инвентаря и журнал наград работают отдельно.'
  };

  async function load(offset = 0, edit) {
    if (saving && !edit) { queued = true; return; }
    const token = ++generation;
    if (edit) saving = true;
    try {
      const args = edit?.action === 'stock_reset' ? edit :
        edit ? {action:'stock_tag',offset,...edit} : {action:'stock_page',offset};
      const next = await call('sessions_events', args);
      if (token === generation) {
        if (next.reset_ticket !== view?.reset_ticket) resetWanted = false;
        view = next; error = '';
      }
    } catch (e) {
      if (token === generation) error = e?.message || 'Не удалось прочитать изменения.';
    } finally {
      if (token === generation && edit) {
        saving = false;
        if (queued) { queued = false; void load(); }
      }
    }
  }

  onMount(() => {
    void load();
    const off = window.tenno?.onBackend?.(e => {
      if (e.event === 'inventory_changed' && e.observations) {
        wallet=null;walletGeneration++;void load();
        if(walletOpen)void balances();
      }
    });
    return () => { generation++; walletGeneration++; off?.(); };
  });
</script>

<details class="changes">
  <summary>
    <strong>Прирост инвентаря</strong>
    <span>{view?.n ? 'Всего +' + view.qty + ' шт.' : 'По снимкам'}</span>
  </summary>
  <p>Обычная синхронизация или импорт сравнивает остатки ресурсов, чертежей и модов. В фоне файл не читается. Видна только разница: полученное и потраченное между снимками может не попасть в список.</p>
  <p>Прирост сам по себе не доказывает фарм. Отметка ниже не добавляет награду, платину или продажу. Награду для сессии подтверди в OCR или внеси вручную один раз.</p>
  {#if error}<p role="alert">{error} <button type="button" disabled={saving} onclick={() => load()}>Обновить</button></p>{/if}
  {#if view}
    <p class="status">{messages[view.status]} {#if view.stamp}Последний учтённый снимок: {date.format(view.stamp * 1000)}.{/if}</p>
    {#if ['baseline','ready','older'].includes(view.status)}
      <details ontoggle={e=>{walletOpen=e.currentTarget.open;if(walletOpen)void balances();}}>
        <summary>Балансы валют по снимкам</summary>
        <p>Платина из поля PremiumCredits. Изменение баланса само по себе не подтверждает сделку.</p>
        {#if wallet}
          {#each wallet.rows as row}
            <p>{date.format(row[0]*1000)} · {['Кредиты','Эндо','Платина'].map((name,i)=>name+' '+(row[i+1]?.toLocaleString('ru-RU')??'—')).join(' · ')}</p>
          {:else}<p>Нет подтверждённых балансов.</p>{/each}
          {#if wallet.count>10}
            <button disabled={!wallet.offset} onclick={()=>balances(wallet.offset-10)}>← Новее</button>
            {wallet.offset+1}–{wallet.offset+wallet.rows.length} из {wallet.count}
            <button disabled={wallet.offset+10>=wallet.count} onclick={()=>balances(wallet.offset+10)}>Старше →</button>
          {/if}
        {/if}
      </details>
    {/if}
    {#if view.reset_ticket}
      {#if resetWanted}
        <p>Новый отсчёт удалит прежнюю локальную историю валют, прироста и его пометки. Награды OCR, добыча в сессиях и торговый журнал не изменятся.</p>
        <button type="button" disabled={saving} onclick={() => load(0,{action:'stock_reset',ticket:view.reset_ticket,confirmed:true})}>Подтвердить удаление и новый отсчёт</button>
        <button type="button" disabled={saving} onclick={() => {resetWanted=false}}>Отмена</button>
      {:else}
        <button type="button" disabled={saving} onclick={() => {resetWanted=true}}>Начать новый отсчёт…</button>
      {/if}
    {/if}
    {#if view.count}
      <small>Последние {view.count} записей из {view.n} с начала сравнения. Пометка источника только для этой строки.</small>
      <ul>
        {#each view.rows as row (row.id)}
          <li>
            <div><b>{row.name}</b> <strong>+{row.quantity}</strong>
              <small>{date.format(row.stamp * 1000)}{row.rank >= 0 ? ' · ранг ' + row.rank : ''}{row.charges >= 0 ? ' · зарядов: ' + row.charges : ''}</small>
            </div>
            <select aria-label={'Источник: ' + row.name} value={row.tag} disabled={saving || view.status === 'saved'}
              onchange={e => load(view.offset, {id:row.id,before:row.tag,tag:e.currentTarget.value})}>
              {#each Object.entries(tags) as [key,title]}<option value={key}>{title}</option>{/each}
            </select>
          </li>
        {/each}
      </ul>
      {#if view.count > 10}
        <nav aria-label="Страницы прироста инвентаря">
          <button type="button" disabled={saving || !view.offset} onclick={() => load(view.offset - 10)}>Назад</button>
          <small>{view.offset + 1}–{view.offset + view.rows.length} / {view.count}</small>
          <button type="button" disabled={saving || view.offset + 10 >= view.count} onclick={() => load(view.offset + 10)}>Далее</button>
        </nav>
      {/if}
    {/if}
  {/if}
</details>

<style>
  .changes { border:1px solid var(--line,#655e48); border-left:2px solid var(--tt-jade,#82bba8); padding:10px 14px; background:#0b1c21cf; }
  summary { cursor:pointer; color:var(--tt-gold,#d4bd86); }
  summary span, small { color:var(--tt-muted,#b0beb9); font-size:12px; }
  summary span { margin-left:8px; }
  p { line-height:1.45; margin:8px 0; font-size:13px; }
  .status, li strong { color:var(--tt-jade,#9bd9bf); }
  ul { padding:0; margin:8px 0; }
  li, nav { display:flex; align-items:center; justify-content:space-between; gap:8px; }
  li { border-top:1px solid var(--line,#575747); padding:6px 0; }
  li div { min-width:0; overflow-wrap:anywhere; }
  li small { display:block; }
  select, button { color:inherit; border:1px solid #6d6750; background:#102127; padding:5px 8px; font:inherit; }
  button:disabled { opacity:.45; }
</style>
