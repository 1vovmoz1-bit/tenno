import { categories } from '../../catalog-search.mjs';

const categoryNames = new Map([...categories,
  ['Recipes', 'Чертежи'], ['Resources', 'Ресурсы'], ['Components', 'Компоненты'], ['Other', 'Другое'],
]);
const guideCategories = new Set(['Fish', 'Ores', 'Gems']);
const russian = value => /[а-яё]/i.test(value);
const fold = value => value.toLowerCase().replace(/ё/g, 'е').trim();
const unknown = 'Неизвестный предмет';

function label(value, id) {
  if (typeof value !== 'string') return '';
  const text = value.trim();
  if (text === id || /^[0-9a-f]{24,64}$/i.test(text)) return '';
  return /^(?:[/\\]|\w+:\S)|^[\w.-]+_[\w.-]+$/.test(text) ? '' : text;
}

export function categoryName(category) {
  return categoryNames.get(category) || (russian(category) && label(category)) || 'Другое';
}

export function collectionName(item, ingredient) {
  const sources = ingredient ? [item, ingredient] : [item];
  for (const row of sources) {
    if (label(row?.name_ru, row?.id)) return label(row.name_ru);
  }
  for (const row of sources) {
    const name = label(row?.name, row?.id);
    if (russian(name)) return name;
    // The fishing/mining guide supplies a curated Russian display alias.
    const alias = guideCategories.has(row?.category) && label(row.search_alias);
    if (alias && russian(alias)) return alias;
  }
  for (const row of sources) {
    const name = label(row?.name, row?.id) || label(row?.name_en, row?.id);
    if (name) return name;
  }
  return unknown;
}

export function searchCollection(items, keyword) {
  const query = fold(keyword);
  if (!query) return items;
  return items.filter(row => [row.name, row.name_ru, row.name_en, row.search_alias,
    row.search_aliases, row.aliases, row.zone, row.habitat]
    .flat().some(value => typeof value === 'string' && fold(value).includes(query)));
}

// Menu entries point to recipe OUTPUT IDs. Only the displayed stock belongs
// to the blueprint. All ingredients stay in the original map used by planCrafts.
export function craftMenu(byId) {
  const menu = [];
  for (const item of byId.values()) {
    if (!item.recipe?.ingredients?.length) continue;
    const blueprints = item.recipe.ingredients.map(part => byId.get(part.id))
      .filter(part => part?.kind === 'blueprint');
    const blueprint = blueprints.length === 1 ? blueprints[0] : null;
    const name = collectionName(item);
    const title = blueprint ? name + ' · Чертёж' : name;
    const aliases = [item.aliases, title, blueprint?.name, blueprint?.name_ru, blueprint?.name_en,
      blueprint?.aliases, blueprint?.search_aliases, blueprint?.search_alias].flat();
    if (blueprint) aliases.push(name + ' Чертёж', 'Чертёж ' + name, (item.name_en || item.name) + ' Blueprint');
    menu.push({...item, title, aliases, blueprint});
  }
  return menu;
}
