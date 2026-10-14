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
    /(?:^|[^a-z])lenses?(?=$|[^a-z])/i.test(identity) ||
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

export function inventoryImageSource(item, resolveImage) {
  return resolveImage(item?.image) || (isLensItem(item) ? LENS_PLACEHOLDER : '');
}

export function inventoryImageError(event, item) {
  const image = event.currentTarget;
  if (isLensItem(item) && !image.src.endsWith('/lens-placeholder.webp')) {
    image.src = LENS_PLACEHOLDER;
    return;
  }
  image.style.display = 'none';
}
