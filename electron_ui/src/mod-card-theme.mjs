// Visual themes never influence trading or item eligibility.
const normalized = value => String(value ?? '').toLocaleLowerCase('ru-RU');
export function modCardTheme(item) {
  if (!item) return 'common';
  const name = normalized([item.name,item.display_name,item.slug,item.game_ref].join(' '));
  const rarity = normalized(item.rarity);
  if (isRequiemFrame(item)) return 'requiem';
  if (isRivenFrame(item)) return 'riven';
  if (/primed|legendary|прайм|легендарн/.test(rarity+' '+name)) return 'primed';
  if (/uncommon|необычн/.test(rarity)) return 'uncommon';
  if (/rare|редк/.test(rarity)) return 'rare';
  // These families identify visual treatment, not the authoritative rarity of an item.
  if (/archon|архонт|galvanized|гальваниз/.test(name)) return 'rare';
  return 'common';
}
// The ready reference's metal palette and decorative set crest are independent.
// Never infer a rarity from a localized title or apply a set ornament to the
// whole rarity class. Unknown metadata keeps a neutral presentation.
const RARITY = Object.freeze({
  common:'common', uncommon:'uncommon', rare:'rare', legendary:'legendary',
  'обычный':'common', 'обычная':'common', 'необычный':'uncommon', 'необычная':'uncommon',
  'редкий':'rare', 'редкая':'rare', 'легендарный':'legendary', 'легендарная':'legendary'
});
export function modFrameRarity(item) {
  const value=normalized(item?.rarity).trim();
  return Object.hasOwn(RARITY,value)?RARITY[value]:'unknown';
}

// Exact catalog identities only. No prefix, substring or translated-name
// guessing; an unverified/missing market item never receives a set badge.
// The game-reference map is extended with verified WFCD identities.
const SET_SLUGS = Object.freeze({
  amars_anguish:'amar', boreals_hatred:'boreal', niras_contempt:'nira',
  gladiator_resolve:'gladiator', umbral_vitality:'umbral',
  physique:'aura', primed_vigor:'primed'
});
// Member uniqueName values verified against WFCD warframe-items Mods.json.
// The set-root Mod Set Mod records are intentionally excluded.
const SET_MEMBERS = Object.freeze({
  amar:['Amar/AmarExilusMod','Amar/AmarMeleeMod','Amar/AmarWarframeMod'],
  boreal:['Boreal/BorealExilusMod','Boreal/BorealMeleeMod','Boreal/BorealWarframeMod'],
  nira:['Nira/NiraExilusMod','Nira/NiraMeleeMod','Nira/NiraWarframeMod'],
  gladiator:['Gladiator/WarframeGladiatorAegisMod','Gladiator/WarframeGladiatorFinesseMod',
    'Gladiator/MeleeGladiatorMightMod','Gladiator/WarframeGladiatorResolveMod',
    'Gladiator/MeleeGladiatorRushMod','Gladiator/MeleeGladiatorViceMod'],
  umbral:['Umbra/WarframeUmbraModA','Umbra/WarframeUmbraModB','Umbra/WarframeUmbraModC']
});
const SET_GAME_REFS = Object.freeze(Object.fromEntries([
  ...Object.entries(SET_MEMBERS).flatMap(([family,refs])=>refs.map(ref=>[
    ('/Lotus/Upgrades/Mods/Sets/'+ref).toLowerCase(),family])),
  ['/lotus/upgrades/mods/aura/playerhealthauramod','aura'],
  ['/lotus/upgrades/mods/warframe/expert/vigormodexpert','primed']
]));
const ROOT_REF = value => typeof value==='string'?value.trim().toLowerCase():'';
const REQUIEM_REF = /^\/lotus\/upgrades\/mods\/immortal\/immortal(?:one|two|three|four|five|six|seven|eight|wildcard)mod$/;
export function isRequiemFrame(item) {
  const ref=ROOT_REF(item?.game_ref);
  if(normalized(item?.category).trim()==='requiem') return true;
  if(ref) return REQUIEM_REF.test(ref);
  return /^(?:requiem(?:[- ]mod)?|реквием(?:[- ]мод)?)$/.test(normalized(item?.type).trim());
}
export function isRivenFrame(item) {
  const ref=ROOT_REF(item?.game_ref);
  if(normalized(item?.category).trim()==='riven') return true;
  if(ref) return ref.startsWith('/lotus/upgrades/mods/randomized/') && ref.includes('mod');
  return /^(?:(?:[a-z ]+ )?riven(?: mod)?|(?:мод )?разлома)$/.test(normalized(item?.type).trim());
}

/** Charges are actual remaining uses from the selected detail, not fusion rank. */
export function modRequiemCharges(item) {
  const charges=item?.charges;
  return isRequiemFrame(item) && Number.isInteger(charges) && charges>=0 && charges<=3 ? charges : null;
}
export function modRequiemRune(item) {
  if(!isRequiemFrame(item)) return '';
  const ref=ROOT_REF(item?.game_ref);
  // Fass is the only supplied original rune. Other Requiems use their
  // own catalog artwork; no shared substitute symbol.
  const fass=ref ? ref==='/lotus/upgrades/mods/immortal/immortalsixmod' :
    Boolean(item?.market_id && item?.slug==='fass');
  return fass?'./wukong/mod-frames/duo/fass-symbol.svg':'';
}
export function modRivenState(item) {
  if(!isRivenFrame(item)) return 'unknown';
  const fromFlag=typeof item?.veiled==='boolean'?(item.veiled?'veiled':'unveiled'):null;
  const fromState=['veiled','unveiled'].includes(item?.riven_state)?item.riven_state:null;
  if(fromFlag && fromState && fromFlag!==fromState) return 'unknown';
  return fromFlag??fromState??'unknown';
}
export function modRequiemCouplets(lines) {
  const text=(Array.isArray(lines)?lines:[]).flatMap(line=>String(line??'').split(/\r?\n/)).map(s=>s.trim()).filter(Boolean);
  if(text.length<2) return [text];
  const cut=Math.ceil(text.length/2);
  return [text.slice(0,cut),text.slice(cut)];
}
function exactFrameFamily(item) {
  const ref = ROOT_REF(item?.game_ref);
  if (Object.hasOwn(SET_GAME_REFS,ref)) return SET_GAME_REFS[ref];
  const slug = typeof item?.slug==='string'?item.slug.toLowerCase():'';
  return item?.market_id && Object.hasOwn(SET_SLUGS,slug) ? SET_SLUGS[slug] : null;
}
const isAuraType=item=>/^(?:aura(?: mod)?|аура)$/i.test(String(item?.type??'').trim());
export function modFrameFamily(item) {
  const special=modCardTheme(item);
  if(special==='riven'||special==='requiem') return special;
  const known=exactFrameFamily(item);
  if(known) return known;
  // Only a bound primed_* listing or a verified Legendary mod with a standalone
  // Prime word can select this crest. Never override a set, Riven or Requiem.
  const title=[item?.name,item?.display_name,item?.name_en,item?.name_ru].join(' ');
  if((item?.market_id && /^primed_[a-z0-9_]+$/i.test(item.slug)) ||
     (modFrameRarity(item)==='legendary' && /(?:^|\s)(?:primed|прайм)(?:$|[\s:])/iu.test(title)))return 'primed';
  return isAuraType(item)||ROOT_REF(item?.game_ref).startsWith('/lotus/upgrades/mods/aura/')?'aura':'plain';
}
export function modFramePresentation(item) {
  const family=modFrameFamily(item);
  const rarity=family==='primed'?'legendary':modFrameRarity(item);
  const duo=family==='riven'||family==='requiem';
  const top=['amar','boreal','nira'].includes(family)?21:family==='gladiator'?15:5;
  return {family,rarity,top,layout:duo?'duo':'reference'};
}
const TYPE_NAMES = Object.freeze({
  aura:'АУРА', stance:'СТОЙКА', warframe:'ВАРФРЕЙМ',
  rifle:'ВИНТОВКА', shotgun:'ДРОБОВИК', pistol:'ПИСТОЛЕТ',
  melee:'БЛИЖНИЙ БОЙ', whips:'ПЛЕТИ', whip:'ПЛЕТИ', archwing:'АРЧВИНГ',
  companion:'КОМПАНЬОН', sentinel:'СТРАЖ', kubrow:'КУБРАУ', kavat:'КАВАТ',
  'beast':'ЗВЕРЬ', 'necramech':'НЕКРАМЕХ',
  'аура':'АУРА', 'стойка':'СТОЙКА', 'варфрейм':'ВАРФРЕЙМ',
  'плети':'ПЛЕТИ', 'ближний бой':'БЛИЖНИЙ БОЙ'
});
export function modFrameTypeLabel(item) {
  const type=normalized(item?.type).trim().replace(/\s+mods?$/,'');
  const family=modFrameFamily(item);
  if(family==='requiem') return 'ПАРАЗОН';
  if(family==='riven') {
    const state=modRivenState(item);
    return state==='veiled'?'СКРЫТО':state==='unveiled'?'РАСКРЫТО':'МОД РАЗЛОМА';
  }
  const ref=ROOT_REF(item?.game_ref);
  const exactWhips=ref==='/lotus/upgrades/mods/sets/nira/nirameleemod' || (item?.market_id && item?.slug==='niras_contempt');
  const label=family==='aura'?'АУРА':exactWhips?'ПЛЕТИ':Object.hasOwn(TYPE_NAMES,type)?TYPE_NAMES[type]:'МОДИФИКАЦИЯ';
  return ['amar','boreal','nira'].includes(family) && label!=='МОДИФИКАЦИЯ'
    ? 'НАБОР · '+label : label;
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
