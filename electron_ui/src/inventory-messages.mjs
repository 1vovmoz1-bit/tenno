const rules = new Intl.PluralRules('ru');

export function orderSummary(count, loaded = false) {
  const form = rules.select(count);
  const noun = form === 'one' ? 'ордер' : form === 'few' ? 'ордера' : 'ордеров';
  const verb = loaded ? 'загружен' : 'получен';
  return `${count} ${noun} ${verb}${form === 'one' ? '' : 'о'}`;
}

export function inventoryEmptyText(state, pending, pageFailed, syncFailed) {
  if (pending) return 'Читаю страницу инвентаря…';
  if (pageFailed) return 'Не удалось загрузить инвентарь. Открой вкладку ещё раз.';
  if (state.inventory_count == null && state.inventory_source === 'file' && !state.verified)
    return 'Неполный файл. Остатки неизвестны.';
  if (!state.inventory_count) {
    if (syncFailed) return 'Синхронизация не удалась. Проверь подключение к игре и нажми «Синхронизировать» ещё раз.';
    if (!state.synced && !state.cached_inventory && !state.verified)
      return 'Инвентарь ещё не синхронизирован. Нажми «Синхронизировать», чтобы загрузить предметы.';
    return 'Инвентарь пуст. В последнем снимке нет предметов.';
  }
  return 'По этому фильтру предметы не найдены. Измени категорию или поиск.';
}
