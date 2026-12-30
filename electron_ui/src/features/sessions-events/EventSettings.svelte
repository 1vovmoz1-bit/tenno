<script>
  let { settings, today, disabled, onsave, oncancel } = $props();
  const events = [
    ['daily', 'Ежедневный сброс'], ['weekly', 'Недельный сброс'],
    ['baro', 'Баро Ки’Тир'], ['standing', 'Сброс репутации']
  ];
  const draft = $state({});
  let remainingDay = $state(null);

  // The backend clears both counters on a name change. Never copy them to
  // another syndicate or re-date a draft after the daily reset.
  const renamed = $derived((draft.standing_name ?? settings.standing_name).trim() !== settings.standing_name);
  const base = $derived(renamed ? { ...settings, standing_limit: null, standing_remaining: null } : settings);
  const stale = $derived(remainingDay !== null && remainingDay !== today);
  const values = $derived({ ...base, ...draft, ...(stale ? { standing_remaining: base.standing_remaining } : {}) });
  const updates = $derived.by(() => {
    const changed = {};
    for (const key of Object.keys(draft)) {
      const value = key === 'standing_name' ? values[key].trim() : values[key];
      if (value !== base[key]) changed[key] = value;
    }
    return changed;
  });
  const invalid = $derived(values.standing_limit != null && values.standing_remaining > values.standing_limit);
  const ready = $derived(!disabled && !invalid && Object.keys(updates).length > 0);

  function amount(input) {
    return input.value === '' ? null : input.valueAsNumber;
  }
</script>

<form onsubmit={event => { event.preventDefault(); if (ready) onsave(updates); }}>
  <h2>Уведомления и лимиты</h2>
  <fieldset disabled={disabled}>
    <div class="choices">
      {#each events as [key, name] (key)}
        <label><input type="checkbox" checked={values[key]} onchange={e => draft[key] = e.currentTarget.checked}/>{name}</label>
      {/each}
    </div>
    <label class="before">
      Предупреждать за
      <input type="number" min="1" max="120" required value={values.before_minutes}
        oninput={e => draft.before_minutes = amount(e.currentTarget)}/> мин. и в момент события
    </label>
    <div class="quiet">
      <label><input type="checkbox" checked={values.quiet_enabled}
        onchange={e => draft.quiet_enabled = e.currentTarget.checked}/>Тихие часы</label>
      <label>с <input type="time" required value={values.quiet_start} oninput={e => draft.quiet_start = e.currentTarget.value}/></label>
      <label>до <input type="time" required value={values.quiet_end} oninput={e => draft.quiet_end = e.currentTarget.value}/></label>
    </div>
    <small>Местное время. При совпадении начала и конца тишина длится сутки.</small>

    <h3>Репутация синдиката</h3>
    <label>Синдикат <input type="text" maxlength="48" placeholder="Название" value={values.standing_name}
      oninput={e => draft.standing_name = e.currentTarget.value}/></label>
    <div class="counters">
      <label>Дневной лимит
        <input type="number" min="0" max="2147483647" placeholder="Неизвестно" value={values.standing_limit ?? ''}
          oninput={e => draft.standing_limit = amount(e.currentTarget)}/>
      </label>
      <label>Осталось сегодня
        <input type="number" min="0" max="2147483647" placeholder="Неизвестно" value={values.standing_remaining ?? ''}
          oninput={e => { remainingDay = today; draft.standing_remaining = amount(e.currentTarget); }}/>
      </label>
    </div>
    <small class:invalid>
      {#if invalid}Остаток превышает дневной лимит.
      {:else if stale}Произошёл ежедневный сброс. Введи новый остаток.
      {:else if renamed}При смене названия укажи лимит и остаток заново.
      {:else}Ручной учёт. Остаток очищается в 00:00 UTC. Пустое поле означает, что данных нет.{/if}
    </small>
  </fieldset>
  <div class="actions">
    <button class="primary" type="submit" disabled={!ready}>Сохранить</button>
    <button type="button" onclick={oncancel}>Отмена</button>
  </div>
</form>

<style>
  h2, h3 { margin: 0; font: 400 clamp(18px, 1.55vw, 24px)/1.2 var(--tt-serif); }
  h2 { padding-bottom: 10px; border-bottom: 1px solid var(--rule); }
  h3 { font-size: 18px; border-top: 1px solid var(--rule); padding: 10px 0; margin-top: 12px; }
  fieldset { border: none; padding: 0; margin: 0; min-width: 0; }
  .choices, .counters { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; margin: 12px 0; }
  .counters { margin-bottom: 5px; }
  .quiet, label, .actions { display: flex; align-items: center; gap: 7px; }
  label { font-size: 13px; }
  .counters label { flex-direction: column; align-items: stretch; gap: 3px; }
  input { margin: 0; padding: 5px 7px; min-width: 0; border: 1px solid #53656a; background: var(--tt-well); color: var(--tt-paper); border-radius: 2px; font: inherit; }
  input[type=text] { flex: 1; }
  input[type=checkbox] { width: 15px; height: 15px; cursor: pointer; accent-color: var(--tt-jade); }
  .before, .quiet { flex-wrap: wrap; margin-bottom: 8px; }
  .before input { width: 62px; }
  .quiet label:first-child { margin-right: auto; }
  .actions { margin-top: 13px; justify-content: flex-end; }
  button { color: var(--tt-gold); font: inherit; background: transparent; padding: 8px 18px; border-radius: 2px; border: 1px solid var(--tt-bronze); }
  button:enabled:hover { background-color: var(--tt-select); filter: brightness(1.1); }
  small { display: block; font-size: 12px; color: var(--tt-muted); }
  .invalid { color: var(--tt-red); }
  @container (max-width: 930px) {
    label { font-size: 12px; }
    .quiet label { gap: 4px; }
  }
</style>
