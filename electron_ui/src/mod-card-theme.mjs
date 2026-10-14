// Visual-only classification. Unknown metadata deliberately falls back to neutral bronze.
export function modCardTheme(item) {
  if (!item) return 'common';
  const text = [item.rarity, item.type, item.category, item.name, item.slug, item.game_ref]
    .filter(value => typeof value === 'string').join(' ').toLowerCase();
  if (/\b(requiem|реквием)\b/.test(text)) return 'requiem';
  if (/\b(riven|разлома|разлом)\b/.test(text)) return 'riven';
  if (/\b(primed|legendary|прайм|легендарн)/.test(text)) return 'primed';
  if (/\b(rare|редк)/.test(text)) return 'rare';
  if (/\b(uncommon|необычн)/.test(text)) return 'uncommon';
  return 'common';
}
