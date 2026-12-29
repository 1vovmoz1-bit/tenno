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
    .replace(/\{DT_[A-Z0-9_]+_COLOR\}|\[DT_[A-Z0-9_]+_COLOR\]|\|DT_[A-Z0-9_]+_COLOR\||\bDT_[A-Z0-9_]+_COLOR\b/g,'')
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


/** If legacy WFCD metadata lacks the fusion limit, visualize only confirmed
 * achieved ranks. Never invent an upper limit or call the card maxed.
 */
export function modUnverifiedRankTicks(item) {
  if (Number.isInteger(item?.fusion_limit)) return [];
  const rank=item?.rank;
  if (!Number.isInteger(rank) || rank<1 || rank>15) return [];
  return Array.from({length:rank},()=>true);
}

/** Polarity names are provided by WFCD. Glyphs approximate Warframe's UI icons. */
const MOD_POLARITIES = Object.freeze({
  madurai:{name:'Madurai',glyph:'V'},
  vazarin:{name:'Vazarin',glyph:'D'},
  naramon:{name:'Naramon',glyph:'—'},
  zenurik:{name:'Zenurik',glyph:'='},
  unairu:{name:'Unairu',glyph:'◇'},
  penjaga:{name:'Penjaga',glyph:'Y'},
  umbra:{name:'Umbra',glyph:'✥'},
  universal:{name:'Universal',glyph:'✦'}
});
export function modPolarity(item) {
  if (typeof item?.polarity !== 'string') return null;
  return MOD_POLARITIES[item.polarity.trim().toLowerCase()] ?? null;
}

/** Neutral slot cost, never the adjusted drain of an equipped slot.
 * Aura/stance capacity bonuses cannot be inferred from this inventory data.
 */
export function modCapacityDrain(item) {
  const base = item?.base_drain;
  const rank = item?.rank;
  const limit = item?.fusion_limit;
  if (!Number.isInteger(base) || base < 1 || base > 100 ||
      !Number.isInteger(rank) || rank < 0 || rank > 15 ||
      !Number.isInteger(limit) || limit < 0 || limit > 15 || rank > limit) return null;
  const kind = String([item?.type,item?.category].join(' ')).toLowerCase();
  if (/aura|stance|requiem|аура|стойка|реквием/.test(kind)) return null;
  return base + rank;
}
