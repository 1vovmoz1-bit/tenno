// Visual themes never influence trading or item eligibility.
const normalized = value => String(value ?? '').toLocaleLowerCase('ru-RU');
export function modCardTheme(item) {
  if (!item) return 'common';
  const kind = normalized([item.category,item.type,item.subtype].join(' '));
  const name = normalized([item.name,item.display_name,item.slug,item.game_ref].join(' '));
  const rarity = normalized(item.rarity);
  if (/requiem|реквием/.test(kind+' '+name)) return 'requiem';
  if (/riven|разлом/.test(kind+' '+name)) return 'riven';
  if (/primed|legendary|прайм|легендарн/.test(rarity+' '+name)) return 'primed';
  if (/uncommon|необычн/.test(rarity)) return 'uncommon';
  if (/rare|редк/.test(rarity)) return 'rare';
  // These families identify visual treatment, not the authoritative rarity of an item.
  if (/archon|архонт|galvanized|гальваниз/.test(name)) return 'rare';
  return 'common';
}
export function sanitizeModCardText(value) {
  return String(value ?? '')
    .replace(/<br\s*\/?>/gi,'\n')
    .replace(/<\/?[a-z][a-z0-9_:-]*(?:\s[^>]*)?>/gi,'')
    .replace(/\s+([,.;:!?])/g,'$1')
    .replace(/[ \t]{2,}/g,' ')
    .trim();
}
export const sanitizeModCardLines = lines => (Array.isArray(lines)?lines:[lines])
  .map(sanitizeModCardText).filter(Boolean);

/** Only draw ranks the metadata actually supports (WFCD fusionLimit). */
export function modFusionPips(item) {
  const limit = item?.fusion_limit;
  const rank = item?.rank;
  if (!Number.isInteger(limit) || limit < 1 || limit > 15 ||
      !Number.isInteger(rank) || rank < 0 || rank > limit) return [];
  return Array.from({length:limit}, (_, index) => index < rank);
}
