export const emptySetup = () => ({rank:null, mastery:null, boosted:null, forma:null});

export function rankLimit(item) {
  return [60,80].includes(item?.max_capacity) ? item.max_capacity / 2 : null;
}

// Compare fixed cells. A missing original polarity is not a blank polarity.
export function cellStatus(slot) {
  if (!slot?.polarity && !slot?.id && !slot?.original) return 'empty';
  if (!slot.original || !slot.polarity) return 'unknown';
  return slot.original===slot.polarity ? 'match' : 'change';
}

export function formaPlan(gear) {
  let changes=0, unknown=0;
  for (const slot of gear.slots) {
    const status=cellStatus(slot);
    if (status==='unknown') unknown++;
    if (status==='change') changes++;
  }
  return {changes,unknown,total:unknown ? null : changes};
}

export function unlockedRank(gear,item) {
  const limit=rankLimit(item);
  if (limit!==40) return limit;
  const applied=gear.setup?.forma;
  if (!Number.isInteger(applied) || applied<0 || applied>999) return null;
  const plan=formaPlan(gear);
  const guaranteed=30+2*(applied+plan.changes);
  return guaranteed>=40 ? 40 : plan.unknown ? null : guaranteed;
}

// Update 38.5: unranked gear starts at 15 + one per two mastery ranks.
// The reactor/catalyst doubles base capacity, never an aura or stance bonus.
export function baseCapacity(gear,item) {
  if (!gear.setup) return gear.capacity; // v1 recorded the actual base, not its inputs
  const {rank,mastery,boosted}=gear.setup;
  const limit=rankLimit(item);
  if (limit==null || rank==null || rank>limit || boosted==null) return null;
  const cap=unlockedRank(gear,item);
  if (rank>30 && (cap==null || rank>cap)) return null;
  if (mastery==null && rank!==(cap ?? limit)) return null;
  if (cap==null && (mastery==null || mastery>30)) return null;
  const floor=mastery==null ? rank : mastery>30 ? mastery : 15+Math.floor(mastery/2);
  return Math.min(cap ?? limit, Math.max(rank,floor))*(boosted ? 2 : 1);
}

// Planning and reservation IPC accept only the existing gameplay fields.
export function loadout(build) {
  return {name:build.name,equipment:build.equipment.map(({id,capacity,slots})=>({
    id,capacity,slots:slots.map(({id,rank,polarity})=>({id,rank,polarity}))
  }))};
}
