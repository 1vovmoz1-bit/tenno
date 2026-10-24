/**
 * Fit translated Warframe mod effects against the *rendered* description area.
 * Cyrillic word lengths, explicit line breaks and UI scaling all matter; a
 * character-count heuristic is not reliable. Shrink text before scrolling;
 * only genuinely unfit descriptions retain the scroll fallback.
 */
export const FONT_STEPS = Object.freeze([16, 15.5, 15, 14.5, 14, 13.5, 13, 12.5, 12, 11.5, 11, 10.5, 10, 9.5, 9, 8.5]);

export function descriptionLines(item, status = '', russianReady = null) {
  const stats = Array.isArray(item?.stats) ? item.stats : [];
  const rank = Math.max(0, Math.min(stats.length - 1, Number(item?.rank) || 0));
  const rankLines = stats[rank];
  const raw = Array.isArray(rankLines) && rankLines.length ? rankLines :
    [item?.description || status || (russianReady === false
      ? 'Русское описание недоступно в WFCD.'
      : 'Русского описания для этого мода пока нет.')];
  // Preserve explicit effect breaks, but remove stray technical spaces.
  return raw.flatMap(value => String(value ?? '').replace(/\\n/g, '\n').split(/\r?\n/))
    .map(value => value.replace(/[\t ]+/g, ' ').trim()).filter(Boolean);
}

export function selectDescriptionSize(measure, steps = FONT_STEPS) {
  for (const size of steps) {
    if (measure(size)) return size;
  }
  return steps[steps.length - 1];
}

/** Svelte action: called again for data updates, geometry and font load. */
export function fitModDescription(node, version) {
  let frame = 0;
  let disposed = false;
  let observer;
  let mutation;
  function fit() {
    frame = 0;
    if (disposed || !node.isConnected || node.clientWidth <= 0 || node.clientHeight <= 0) return;
    const chosen = selectDescriptionSize(size => {
      node.style.fontSize = `${size}px`;
      // Compact line spacing applies only after the standard sizes fail.
      node.style.lineHeight = size <= 11 ? '1.13' : '1.22';
      // scrollHeight includes all wrapped text even when overflow-y:auto.
      return node.scrollHeight <= node.clientHeight + 1 && node.scrollWidth <= node.clientWidth + 1;
    });
    node.style.fontSize = `${chosen}px`;
    node.style.lineHeight = chosen <= 11 ? '1.13' : '1.22';
    node.dataset.fitPreset = chosen >= 14.5 ? 'short' : chosen >= 13 ? 'medium' : 'long';
    node.dataset.fitScrollable = String(node.scrollHeight > node.clientHeight + 1);
    node.scrollTop = 0;
  }
  function schedule() {
    if (disposed || frame) return;
    frame = requestAnimationFrame(fit);
  }
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(schedule);
    observer.observe(node);
  }
  if (typeof MutationObserver !== 'undefined') {
    mutation = new MutationObserver(schedule);
    mutation.observe(node, {subtree: true, characterData: true, childList: true});
  }
  if (typeof document !== 'undefined' && document.fonts?.ready) {
    document.fonts.ready.then(schedule).catch(() => {});
  }
  schedule();
  return {
    update(next) { version = next; schedule(); },
    destroy() {
      disposed = true;
      if (frame) cancelAnimationFrame(frame);
      observer?.disconnect();
      mutation?.disconnect();
    }
  };
}
