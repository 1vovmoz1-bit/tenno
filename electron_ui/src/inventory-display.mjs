import {relicArt, runeArt} from './relic-art.mjs';
import {isRequiemFrame} from './mod-card-theme.mjs';

/**
 * Display-only item identity and image fallback for inventory cards.
 * The backend category "prime" is the "Blueprints/parts" inventory tab,
 * not proof that an item belongs to Prime equipment.
 */
export const LENS_PLACEHOLDER = './wukong/items/lens-placeholder.webp';

export function isLensItem(item) {
  if (!item) return false;
  const identity = [item.display_name, item.name, item.slug, item.game_name, item.game_ref]
    .filter(value => typeof value === 'string').join(' ');
  return /линз/iu.test(identity) ||
    /(?:^|[^a-z])lens(?:es)?(?=$|[^a-z])/i.test(identity) ||
    /focuslens/i.test(identity);
}

function isBlueprint(item) {
  return item?.source === 'Recipes' ||
    /blueprint|черт[её]ж/iu.test([item?.name, item?.display_name, item?.slug, item?.game_ref].join(' '));
}

export function inventoryTypeLabel(item) {
  if (isLensItem(item)) return isBlueprint(item) ? 'Чертёж линзы' : 'Линза';
  if (item?.category === 'prime') {
    if (isBlueprint(item)) return 'Чертёж';
    const name = [item?.name, item?.display_name, item?.slug].join(' ');
    return /(?:^|[\s_-])prime(?:$|[\s_-])|прайм/iu.test(name) ? 'Прайм-компонент' : 'Компонент';
  }
  return ({mods:'Мод',requiem:'Реквием-мод',arcanes:'Аркан',relics:'Реликвия',misc:'Предмет'})[item?.category] || 'Предмет Warframe';
}

export function inventoryImageSources(item, resolveImage) {
  if (item?.category === 'relics') {
    const art = relicArt(item);
    if (art) return [art];
  }
  if (isRequiemFrame(item)) {
    const rune = runeArt(item);
    if (rune) return [rune];
  }
  const keys = Array.isArray(item?.images) && item.images.length ? item.images : [item?.image];
  // Older inventory rows may still include a complete WFM card as a fallback.
  const mod = item?.category === 'mods' || item?.category === 'requiem';
  const sources = keys.filter(key => !mod || !/^wfm\//i.test(key))
    .map(key => resolveImage(key)).filter(Boolean);
  if (isLensItem(item)) sources.push(LENS_PLACEHOLDER);
  return [...new Set(sources)];
}

export function inventoryImageSource(item, resolveImage) {
  return inventoryImageSources(item, resolveImage)[0] || '';
}

export function inventoryImageLoaded(event) {
  event.currentTarget.style.display = '';
}

export function inventoryImageError(event, item, resolveImage) {
  const image = event.currentTarget;
  const sources = inventoryImageSources(item, resolveImage);
  const current = image.getAttribute('src');
  const next = sources.indexOf(current) + 1;
  if (next > 0 && next < sources.length) {
    image.src = sources[next];
  } else {
    image.style.display = 'none';
  }
}
