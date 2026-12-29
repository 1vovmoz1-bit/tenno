// readItems is a lazy, read-only projection of one profile. The host supplies
// a stable, opaque local profile key (never an inventory fingerprint or token).
const statuses = new Set(['mastered', 'unmastered']);

function project(rows) {
  const seen = new Set();
  return rows.map(row => {
    if (!row?.id?.trim() || seen.has(row.id) || ![row.name, row.name_ru, row.name_en]
        .some(value => typeof value === 'string' && value.trim())
        || !['item', 'blueprint', 'component'].includes(row.kind)) {
      throw new Error('Некорректная запись коллекции');
    }
    seen.add(row.id);
    const quantity = Number.isSafeInteger(row.quantity) && row.quantity >= 0 ? row.quantity : null;
    const owned = quantity !== null ? quantity > 0 : typeof row.owned === 'boolean' ? row.owned : null;
    const xp = row.kind === 'item' && row.mastery?.source === 'XPInfo'
      && statuses.has(row.mastery.status) ? row.mastery.status : null;
    return {...row, quantity, owned, xp};
  });
}

export function createCollectionAdapter({readItems, storage, profile}) {
  const key = typeof profile === 'string' && profile.trim()
    ? 'tenno.collection.mastery.v1.' + profile : null;
  let rows = [];
  let request = 0;

  function readMarks() {
    if (!key || !storage) throw new Error('Нет хранилища отметок');
    const entries = JSON.parse(storage.getItem(key) ?? '[]');
    if (!Array.isArray(entries) || !entries.every(entry =>
      Array.isArray(entry) && entry.length === 2 && typeof entry[0] === 'string' && statuses.has(entry[1])
    )) throw new Error('Повреждены отметки мастерства');
    return new Map(entries);
  }

  function view(marks, writable) {
    const items = rows.map(row => {
      const manual = row.kind === 'item' ? marks.get(row.id) : null;
      const mastery = manual ? {status: manual, source: 'manual'}
        : {status: row.xp ?? 'unknown', source: row.xp ? 'XPInfo' : null};
      return {...row, mastery};
    });
    return {items, writable};
  }

  return {
    async load() {
      const current = ++request;
      const result = project(await readItems());
      if (current !== request) throw new Error('Запрос коллекции устарел');
      rows = result;
      let marks;
      try {
        marks = readMarks();
      } catch {
        // Keep the collection usable without silently destroying existing marks.
        return view(new Map(), false);
      }
      return view(marks, true);
    },
    setMastery(id, status) {
      if (!rows.some(row => row.id === id && row.kind === 'item')
          || (status !== null && !statuses.has(status))) {
        throw new Error('Недопустимая отметка мастерства');
      }
      const marks = readMarks();
      if (status === null) marks.delete(id);
      else marks.set(id, status);
      storage.setItem(key, JSON.stringify([...marks]));
      return view(marks, true);
    },
  };
}
