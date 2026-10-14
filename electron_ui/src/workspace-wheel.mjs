/**
 * Handle actual wheel rotation for the vertically scrollable workspace.
 * Uses the document capture phase so cards, filters and overlays cannot
 * swallow wheel input; deliberately does not handle middle-button presses.
 */
export function installWorkspaceWheel(workspace) {
  if (!workspace) return {destroy() {}};

  const doc = workspace.ownerDocument;
  const source = doc || workspace;

  function onWheel(event) {
    if (event.ctrlKey || event.metaKey || event.shiftKey ||
        !Number.isFinite(event.deltaY) || event.deltaY === 0 ||
        Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;

    const target = event.target?.nodeType === 1 ? event.target : event.target?.parentElement;
    if (!target || target.closest?.('.sidebar, [role="dialog"], .tenno-item-dialog-backdrop')) return;

    // The workspace is the sole vertical scroll root for every tab.
    // Never rely on cancelable/defaultPrevented or scrollable nested panels
    // to decide whether its scroll position is allowed to change.
    const limit = workspace.scrollHeight - workspace.clientHeight;
    if (limit <= 0) return;
    const pixels = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? workspace.clientHeight : 1);
    workspace.scrollTop = Math.max(0, Math.min(limit, workspace.scrollTop + pixels));
    if (event.cancelable) event.preventDefault();
  }

  source.addEventListener('wheel', onWheel, {capture: true, passive: false});
  return {destroy() {source.removeEventListener('wheel', onWheel, true);}};
}
