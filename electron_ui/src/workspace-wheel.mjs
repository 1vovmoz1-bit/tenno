/**
 * One vertical wheel scroll target for all Tenno Trade tabs.
 * No middle-button gesture or horizontal page scrolling.
 */
export function installWorkspaceWheel(workspace) {
  if (!workspace) return {destroy() {}};

  const doc = workspace.ownerDocument;
  const listenerTarget = doc || workspace;
  const shell = workspace.closest?.('.shell');

  function onWheel(event) {
    if (!event.cancelable || event.ctrlKey || event.metaKey || event.shiftKey ||
        !event.deltaY || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;

    const target = event.target?.nodeType === 1 ? event.target : event.target?.parentElement;
    if (!target || (shell && !shell.contains(target))) return;
    // Keep navigation and open dialogs independent of the page.
    if (target.closest?.('.sidebar, [role="dialog"], .tenno-item-dialog-backdrop')) return;

    const max = workspace.scrollHeight - workspace.clientHeight;
    if (max <= 0) return;
    const multiplier = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? workspace.clientHeight : 1;

    // Intercept all wheel movement inside the page, even over inputs, filters,
    // buttons, cards, tables and decorative layers.
    event.preventDefault();
    workspace.scrollTop = Math.max(0, Math.min(max, workspace.scrollTop + event.deltaY * multiplier));
  }

  listenerTarget.addEventListener('wheel', onWheel, {capture: true, passive: false});
  return {destroy() {listenerTarget.removeEventListener('wheel', onWheel, true);}};
}
