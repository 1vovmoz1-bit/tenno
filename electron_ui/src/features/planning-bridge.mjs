// The Electron user-data partition scopes these preferences. Never persist stock,
// prices, profile credentials or the catalog in the renderer.
export function preferences(storage, key, valid, warn) {
  let writable = true;
  let values = [];
  try {
    const saved = JSON.parse(storage.getItem(key) ?? '[]');
    if (!Array.isArray(saved) || !saved.every(valid)) throw new Error();
    values = saved;
  } catch {
    writable = false;
    warn('Не удалось прочитать пожелания. Изменения останутся в этом окне.');
  }
  return {
    get values() { return values; },
    save(next) {
      values = next;
      if (!writable) return;
      try { storage.setItem(key, JSON.stringify(next)); }
      catch { warn('Не удалось сохранить пожелания на этом устройстве.'); }
    }
  };
}

// Only stock actually consumed by the existing planner is eligible. Part.used
// may also include surplus produced during this plan, so cap by original stock.
export function reserveNeeds(plan, items, keys) {
  const needs = new Map();
  function visit(parent) {
    for (const part of parent.children) {
      const owned = items.get(part.id)?.quantity;
      if (Object.hasOwn(keys, part.id) && owned > 0 && part.used > 0) {
        needs.set(part.id, Math.min(owned, (needs.get(part.id) || 0) + part.used));
      }
      visit(part);
    }
  }
  plan.roots.forEach(visit);
  return Object.fromEntries(needs);
}

export async function call(command, args = {}) {
  const reply = await window.tenno.call(command, args);
  if (!reply?.ok) throw new Error(reply?.error || 'Нет ответа от приложения.');
  return reply.data;
}

// Keep one validated projection in this window only. A remount always
// checks the backend, including after inventory or catalog changes.
let cachedCollection;
export function collectionReader(send = call) {
  let active;
  return {
    async read() {
      const request = active = crypto.randomUUID();
      const previous = cachedCollection;
      try {
        const reply = await send('collection_snapshot', {
          planner:true, request, craft_details:true, known:previous?.version
        });
        if (request !== active || reply.cancelled) throw new DOMException('Cancelled', 'AbortError');
        return cachedCollection = reply.unchanged ? previous : reply;
      } finally {
        if (active === request) active = null;
      }
    },
    close() {
      if (!active) return;
      const request = active;
      active = null;
      void send('collection_snapshot', {planner:true, request, cancel:true}).catch(() => {});
    }
  };
}

// Keep the first render local. When the encyclopedia has never been opened,
// share one public refresh across planning tabs without sending the whole catalog.
let warming;
export function warmPlanningCatalog() {
  warming ??= call('collection_snapshot',{warm_only:true}).finally(()=>{warming=undefined;});
  return warming;
}
