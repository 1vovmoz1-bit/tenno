const numericVariants = [
  ['rank', 'max_rank', 'Ранг'],
  ['charges', 'max_charges', 'Заряды'],
  ['amber_stars', 'max_amber_stars', 'Янтарные звёзды'],
  ['cyan_stars', 'max_cyan_stars', 'Голубые звёзды']
];

export function variantFields(item) {
  const fields = [];
  for (const [key, limit, label] of numericVariants) {
    const max = item?.[limit];
    if (Number.isSafeInteger(max) && max >= 0 && max <= 100) {
      fields.push({key, label, options: Array.from({length:max + 1}, (_, i) => i)});
    }
  }
  if (item?.subtypes?.length) fields.push({key:'subtype', label:'Вариант', options:[...new Set(item.subtypes)]});
  return fields;
}

export function variantText(row, subtypeLabels = {}) {
  const parts = [];
  for (const [key, , label] of numericVariants) {
    if (Number.isSafeInteger(row?.[key])) parts.push(label + ' ' + row[key]);
  }
  if (row?.subtype) parts.push(Object.hasOwn(subtypeLabels, row.subtype) ? subtypeLabels[row.subtype] : 'Другой вариант');
  return parts.join(' · ');
}

export function quoteIsFresh(book, now = Date.now()) {
  return Boolean(book?.stale === false && Number.isFinite(book.checked) && book.checked > 0 &&
    book.checked * 1000 <= now + 1000 && Number.isFinite(book.ttl) && book.ttl > 0 &&
    now < (book.checked + book.ttl) * 1000);
}

export function orderIssue({item, variant, fields, side, price, quantity, perTrade, available, stockReason}) {
  if (item?.tradable !== true) return 'Для этого предмета WFM не подтвердил возможность торговли.';
  const missing = fields.filter(f => !f.options.includes(variant[f.key]));
  if (missing.length) return 'Для публикации укажи точный вариант (' + missing.map(f => f.label.toLowerCase()).join(', ') + ').';
  if (side === 'sell') {
    if (!Number.isSafeInteger(available)) return stockReason || 'Доступный остаток не подтверждён.';
    if (available < 1) return stockReason || 'Нет свободных экземпляров этого варианта.';
    if (quantity > available) return 'Количество превышает доступный остаток (' + available + ' шт.).';
  }
  if (!Number.isSafeInteger(price) || price < 1 || price > 900000) return 'Введи цену от 1 до 900 000 пл.';
  if (!Number.isSafeInteger(quantity) || quantity < 1 || quantity > 9999) return 'Укажи от 1 до 9 999 шт.';
  if (!Number.isSafeInteger(perTrade) || perTrade < 1 || perTrade > 6) return 'В лоте может быть от 1 до 6 шт.';
  if (quantity % perTrade !== 0) return 'Количество должно быть кратно размеру лота.';
  return '';
}
