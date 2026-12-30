export const categories = [
  ['all','Все категории'], ['Warframes','Варфреймы'], ['Primary','Основное'],
  ['Secondary','Вторичное'], ['Melee','Ближний бой'], ['Arch-Gun','Арч-пушки'],
  ['Arch-Melee','Арч-ближнее'], ['Archwing','Арчвинги'], ['SentinelWeapons','Оружие стражей'],
  ['Fish','Рыба'], ['Ores','Руда'], ['Gems','Самоцветы']
];
export const guideCategories = [...categories, ['Relics','Реликвии'], ['Market','Другие предметы WFM']];
const fold = value => String(value || '').toLowerCase().replace(/ё/g, 'е').replace(/[\s_‐‑–-]+/g,' ').trim();
// Russian keyboard lookalikes in relic codes, e.g. «Лит А1».
const codeLetters={а:'a',в:'b',е:'e',к:'k',м:'m',н:'h',о:'o',р:'p',с:'c',т:'t',у:'y',х:'x'};
export function searchCatalog(items, keyword, category) {
  const query = fold(keyword);
  const relicQuery=query.replace(/[авекмнорстух](?=\d{1,4}\b)/g,letter=>codeLetters[letter]);
  const rows = category === 'all' ? items : items.filter(row => row.category === category);
  if (!query) return rows;
  const words=query.split(' '), relicWords=relicQuery.split(' ');
  const exact=[], prefix=[], partial=[];
  for (const row of rows) {
    const relic=row.category==='Relics';
    const phrase=relic?relicQuery:query;
    const names=[row.name,row.name_ru,row.search_alias].map(fold);
    if (names.includes(phrase)) exact.push(row);
    else if (names.some(name=>name.startsWith(phrase))) prefix.push(row);
    else {
      const fields=[...names,fold(row.zone),fold(row.habitat)];
      if ((relic?relicWords:words).every(word=>fields.some(field=>field.includes(word)))) partial.push(row);
    }
  }
  return exact.concat(prefix,partial);
}
export function catalogImage(key) {
  return typeof key === 'string' && /^[a-zA-Z0-9_/.-]{1,220}$/.test(key) &&
    !key.includes('..') && /\.(png|jpe?g|webp)$/i.test(key)
    ? 'tenno-image://asset/item?scope=database&key=' + encodeURIComponent(key) : '';
}
