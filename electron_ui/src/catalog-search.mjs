export const categories = [
  ['all','Все категории'], ['Warframes','Варфреймы'], ['Primary','Основное'],
  ['Secondary','Вторичное'], ['Melee','Ближний бой'], ['Arch-Gun','Арч-пушки'],
  ['Arch-Melee','Арч-ближнее'], ['Archwing','Арчвинги'], ['SentinelWeapons','Оружие стражей'],
  ['Fish','Рыба'], ['Ores','Руда'], ['Gems','Самоцветы']
];
const fold = value => String(value || '').toLowerCase().replace(/ё/g, 'е').trim();
export function searchCatalog(items, keyword, category) {
  const query = fold(keyword);
  return items.filter(row => (category === 'all' || row.category === category) &&
    (!query || [row.name, row.name_ru, row.search_alias, row.zone, row.habitat]
      .some(value => fold(value).includes(query))));
}
export function catalogImage(key) {
  return typeof key === 'string' && /^[a-zA-Z0-9_/.-]{1,220}$/.test(key) &&
    !key.includes('..') && /\.(png|jpe?g|webp)$/i.test(key)
    ? 'tenno-image://asset/item?scope=database&key=' + encodeURIComponent(key) : '';
}
