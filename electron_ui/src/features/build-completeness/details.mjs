import {specialBase} from './engine.mjs';
import { modCapacityDrain } from '../../mod-card-theme.mjs';

export function describeSlot(mod, slot, result) {
  const effective = result?.drain ?? null;
  if (!slot?.id) return { stock: 'Нет', reason: 'Пустой слот', base: null, effective };
  if (mod?.id !== slot.id || mod.kind !== 'mod') {
    return { stock: 'Неизвестно', reason: 'Нет данных о моде', base: null, effective };
  }

  const extra = specialBase(mod,slot.rank);
  const base = extra !== null ? -extra : mod.base_drain===0 && mod.fits ? slot.rank :
    modCapacityDrain({ ...mod, rank: slot.rank, fusion_limit: mod.max_rank });
  if (!Array.isArray(mod.stacks) || mod.stacks.some(s => !Number.isSafeInteger(s.quantity) || s.quantity < 0)) {
    return { stock: 'Неизвестно', reason: 'Нет данных об инвентаре', base, effective };
  }

  // Stock includes higher ranks and copies allocated to other slots by evaluate().
  const count = mod.stacks.reduce((sum, s) => sum + s.quantity, 0);
  const partial = mod.stacks_complete === false;
  const stock = count ? (partial ? 'Не менее ' : '') + count + ' шт.' : partial ? 'Неизвестно' : 'Нет';
  return { stock, reason: result?.invalidReason || explain(mod, slot.rank, result?.status, count), base, effective };
}

function explain(mod, target, status, count) {
  if (status === 'ready') return 'Ранг совпадает';
  if (status === 'upgrade') return 'Нужно повысить ранг';
  const valid = rank => Number.isInteger(rank) && rank >= 0 && rank <= 15 &&
    (mod.max_rank == null || (Number.isSafeInteger(mod.max_rank) && rank <= mod.max_rank));
  if (status !== 'missing') {
    if (valid(target) && mod.stacks_complete === false) return 'Неполный снимок: подходящая копия не подтверждена';
    return valid(target) ? 'Ранг копии неизвестен' : 'Недопустимый ранг мода';
  }
  if (!count) return 'Нет этой версии в инвентаре';
  if (mod.stacks.some(s => s.quantity && valid(s.rank) && s.rank <= target))
    return 'Подходящие копии уже в билде';
  if (mod.stacks.every(s => !s.quantity || (valid(s.rank) && s.rank > target)))
    return 'Ранг выше цели. Снизить нельзя';
  return 'Нет свободной подходящей копии';
}

export function modEffects(mod,rank) {
  const lines=mod?.stats_ru?.[rank];
  const stats=lines?.length ? lines : mod?.stats_en?.[rank] ?? [];
  const description=mod?.description_ru || (!lines?.length && mod?.description_en);
  const clean=text=>text.replace(/\\n/g,'\n').replace(/<[^>]*>/g,'').trim();
  return [...new Set([...stats,description].filter(Boolean).map(clean).filter(Boolean))];
}
