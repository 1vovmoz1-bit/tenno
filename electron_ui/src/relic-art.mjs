// Display only. Never infer trade identity, probability or refinement from an icon.
const tiers = new Map([
  ['лит','lith'], ['мезо','meso'], ['нео','neo'], ['акси','axi'],
  ['реквием','requiem'], ['омния','omnia']
]);
for (const tier of [...tiers.values()]) tiers.set(tier,tier);
const runes = new Map([
  ['лок','lohk'], ['ксета','xata'], ['джаху','jahu'], ['воум','vome'],
  ['риз','ris'], ['фэз','fass'], ['нетра','netra'], ['кхра','khra'], ['аул','oull']
]);
for (const rune of [...runes.values()]) runes.set(rune,rune);
const immortal = new Map(['one','two','three','four','five','six','seven','eight','wildcard']
  .map((key,i) => ['/lotus/upgrades/mods/immortal/immortal'+key+'mod',
    ['lohk','xata','jahu','vome','ris','fass','netra','khra','oull'][i]]));
const asset = key => './relic-art/' + key + '.svg';

export function fissureArt(row) {
  const tier = tiers.get(String(row?.tier || row?.name || '').trim().toLowerCase());
  return tier ? asset('fissure-' + tier) : '';
}

export function runeArt(row) {
  const ref = immortal.get(String(row?.game_ref || row?.id || '').toLowerCase());
  if (ref) return asset('rune-' + ref);
  for (const value of [row?.slug,row?.id,row?.name_en,row?.name_ru,row?.name,row?.display_name]) {
    const rune = runes.get(String(value || '').trim().toLowerCase().replace(/^drop:/,''));
    if (rune) return asset('rune-' + rune);
  }
  return '';
}

export function relicArt(row) {
  const ref = row?.game_ref || row?.ref || '';
  if (ref === '/Lotus/Types/Game/Projections/T5VoidProjectionImmortalOmniA') return asset('eterna');
  if (/^\/Lotus\/Types\/Game\/Projections\/T5VoidProjectionImmortal[A-D](Bronze|Silver|Gold|Platinum)$/.test(ref)) return asset('requiem');
  for (const value of [row?.id,row?.name_en,row?.name_ru,row?.name,row?.display_name,row?.game_name,row?.slug]) {
    const tokens = String(value || '').toLowerCase().split(/[\s_()«»:-]+/);
    if (tokens.includes('eterna') || tokens.includes('этерна')) return asset('eterna');
    const tier = tokens.map(t => tiers.get(t)).find(Boolean);
    if (tier && tier !== 'omnia') return asset(tier);
  }
  return '';
}
