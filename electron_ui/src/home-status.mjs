// Project only source evidence already held by Home. No network, timers or auth probes.
export function homeStep(state, failed=false) {
  const block=String(state.sell_block_reason||'').trim();
  const stamp=String(state.synced||'');
  const match=stamp.match(/^(\d{4})-(\d{2})-(\d{2}) (\d{2}:\d{2}) UTC$/);
  const when=match ? `${match[3]}.${match[2]}.${match[1]} · ${match[4]} UTC` : '';
  const seen=state.cached_inventory || state.verified || state.inventory_count>0 || !!stamp;
  if (!seen && !Object.hasOwn(state,'synced')) {
    return failed
      ? {title:'Не удалось прочитать состояние', detail:'Причину можно посмотреть в журнале приложения.',route:'journal',action:'Диагностика',tone:'warn'}
      : {title:'Читаем локальные данные…',detail:'Проверяем, сохранён ли игровой снимок.',tone:'quiet'};
  }
  if (!seen) return {title:'Добавь свой инвентарь',detail:'Открой «Предметы» и нажми «Синхронизировать». Вход в WFM для этого не нужен.',route:'items',action:'Открыть предметы',tone:'next'};
  if (state.cached_inventory) return {title:'Сохранённый снимок',detail:(when?when+'. ':'Время снимка неизвестно. ')+'Можно смотреть предметы. Для продажи нужна синхронизация.',route:'items',action:'К предметам',tone:'warn'};
  if (!state.verified || block) return {title:'Снимок требует проверки',detail:block||'Полнота данных не подтверждена. Синхронизируй инвентарь перед продажей.',route:'items',action:'К предметам',tone:'warn'};
  return {title:'Игровой снимок',detail:when||'Время снимка неизвестно.',route:'items',action:'К предметам',tone:'ready'};
}

export function homeQuoteLabel(metrics, valuation) {
  if(metrics.priced==null || !Number.isInteger(valuation?.freshItems) || !Number.isInteger(valuation?.staleItems))
    return 'Цены WFM · нет данных';
  if(!metrics.priced) return 'Нет известных цен WFM';
  if(valuation.staleItems>0) return `С ценой · устарело: ${valuation.staleItems}`;
  return 'С ценой WFM';
}


export function homeOrdersText(connected, known, stale, loading, failed) {
  if(connected==null) return 'Статус входа в WFM пока неизвестен';
  if(!connected) return 'Личные ордера видны после входа в WFM';
  if(loading) return 'Получаем ордера с WFM…';
  if(stale) return 'Список ордеров не подтверждён. Обнови его перед изменениями.';
  if(known) return 'Активных ордеров пока нет';
  if(failed) return 'Не удалось получить ордера с WFM. Нажми «Обновить», чтобы попробовать снова.';
  return 'Ордера ещё не загружены';
}

// Last successful local read and game snapshot time have different meanings.
// Use only the backend's trust decision for trading.
export function inventoryStatus(state, failed, syncError, minute) {
  const step = homeStep(state, failed);
  const known = state.verified || state.cached_inventory;
  const source = state.cached_inventory ? 'Кэш' : state.inventory_source === 'events' ? 'JSON · события' : state.inventory_source === 'file' ? 'Файл JSON'
    : state.inventory_source === 'helper' ? 'Warframe · helper' : '';
  const saved = Date.parse(state.inventory_saved_at);
  const when = Number.isFinite(saved) ? new Date(saved).toLocaleString('ru-RU',
    {day:'2-digit', month:'2-digit', year:'numeric', hour:'2-digit', minute:'2-digit'}) : '—';
  const summary = [source, known ? 'Загружено ' + when : ''].filter(Boolean).join(' · ');
  if (syncError) {
    const reason = /код helper: 3\)/.test(syncError)
      ? 'Код 3. Helper не получил авторизацию игры. Заверши вход в Warframe и повтори.'
      : String(syncError).slice(0, 220);
    return {tone:'warn', title:known ? 'Предыдущий снимок' : 'Нет подтверждённых данных',
      detail:[summary, reason].filter(Boolean).join(' · ')};
  }
  if (!source) return step;
  if (!known) return {...step, title:source+' · Неполные данные'};
  const stamp = Date.parse(String(state.synced).replace(' ', 'T').replace(' UTC','Z'));
  const expired = Number.isFinite(stamp) && minute - stamp / 60000 >= 1440;
  if (step.tone === 'ready' && expired)
    return {...step, tone:'warn', title:summary, detail:'Снимку больше суток. Повтори синхронизацию.'};
  return {...step, title:summary, detail:step.tone === 'ready' ? 'Проверено · В игре '+step.detail : step.detail};
}
