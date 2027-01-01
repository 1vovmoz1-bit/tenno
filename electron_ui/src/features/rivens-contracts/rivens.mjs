import {modRivenState} from '../../mod-card-theme.mjs';

export const states = {unveiled:'Раскрыт', veiled:'Не раскрыт', unknown:'Раскрытие неизвестно'};
export const polarities = {madurai:'Мадурай', vazarin:'Вазарин', naramon:'Нарамон',
  zenurik:'Зенурик', unairu:'Унайру', penjaga:'Пенджага', umbra:'Умбра', universal:'Универсальная'};
export const polarityName = value => Object.hasOwn(polarities,value?.toLowerCase()) ?
  polarities[value.toLowerCase()] : value || '—';
export const shortId = row => row.key.replace(/^import-/, '').slice(0,8).toUpperCase();
const normalize = text => String(text ?? '').trim().toLowerCase().replaceAll('ё','е').replace(/\s+/gu,' ');
const unsigned = n => Number.isSafeInteger(n) && n >= 0 ? n : null;
const text = s => typeof s === 'string' ? s.trim() : '';
const number = new Intl.NumberFormat('ru-RU',{maximumSignificantDigits:15,signDisplay:'exceptZero'});
export const magnitude = a => number.format(a.value) + a.unit;
export const propertyLine = a => magnitude(a) + ' ' + a.name;

export function instance(row = {}) {
  const riven_state = modRivenState({...row, category:'riven'});
  const unveiled = riven_state === 'unveiled';
  const attributes = unveiled && Array.isArray(row.attributes) ? row.attributes.filter(a =>
    text(a?.name) && Number.isFinite(a.value) && typeof a.positive === 'boolean' &&
    ['%', 'x', '', 'м', 'с'].includes(a.unit)).map(({name,unit,positive,value})=>({name,unit,positive,value})) : [];
  return {
    key:row.key, category:'riven', riven_state, uncertain:!!row.uncertain,
    count:unsigned(row.count) || 1, weapon:unveiled ? text(row.weapon) : '',
    family:text(row.family), rank:unsigned(row.rank), cycles:unsigned(row.cycles),
    polarity:text(row.polarity), attributes
  };
}

function compare(item, other) {
  if (!item.weapon || normalize(item.weapon) !== normalize(other.weapon)) return null;
  const matches = [item.weapon], differences = [];
  const remaining = [...other.attributes];
  for (const attr of item.attributes) {
    const index = remaining.findIndex(a => normalize(a.name) === normalize(attr.name) &&
      a.positive === attr.positive && a.unit === attr.unit);
    if (index < 0) {
      differences.push('Только у вас · ' + propertyLine(attr));
      continue;
    }
    const [peer] = remaining.splice(index, 1);
    matches.push(attr.name);
    if (peer.value !== attr.value) differences.push(attr.name + ' ' + magnitude(attr) + ' → ' + magnitude(peer));
  }
  if (matches.length < 2) return null;
  for (const attr of remaining) differences.push('Только в предложении · ' + propertyLine(attr));
  for (const [field, label] of [['family','Семейство'],['rank','Ранг'],['cycles','Циклы'],['polarity','Полярность']]) {
    const display = value => field === 'polarity' ? polarityName(value) : String(value ?? '') || '—';
    const left = display(item[field]), right = display(other[field]);
    if (left === '—' || right === '—') differences.push(label + ' · нет данных для сравнения');
    else if (normalize(left) === normalize(right)) matches.push(label.toLowerCase() + ' ' + left);
    else differences.push(label + ' ' + left + ' → ' + right);
  }
  return {matches, differences};
}

// One public asking price per listing. Never use ordinary mod orders or sales.
export function sample(row, offers = [], now = Date.now()) {
  const selected = instance(row);
  const unique = new Map();
  for (const offer of offers) {
    const id = text(offer.id);
    if (!id || !unsigned(offer.price) || !unsigned(offer.updated) || offer.updated > now) continue;
    if (!unique.has(id) || unique.get(id).updated < offer.updated) unique.set(id,offer);
  }
  const rows = [];
  for (const offer of unique.values()) {
    const details = compare(selected, instance(offer));
    if (details) rows.push({...details, id:offer.id, price:offer.price, age:now-offer.updated});
  }
  rows.sort((a,b) => a.age - b.age);
  const prices = rows.map(r => r.price);
  return {rows, range:rows.length > 1 ? [Math.min(...prices),Math.max(...prices)] : null};
}

export function ageLabel(ms) {
  if (ms < 60000) return 'меньше минуты назад';
  const minutes = Math.floor(ms / 60000);
  if (minutes < 60) return minutes + ' мин назад';
  if (minutes < 1440) return Math.floor(minutes / 60) + ' ч назад';
  return Math.floor(minutes / 1440) + ' дн. назад';
}
