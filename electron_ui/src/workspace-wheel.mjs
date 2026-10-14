/**
 * Chain vertical wheel scrolling from an exhausted nested panel back to the
 * shared workspace. Normal wheel scrolling and nested panel scrolling remain
 * native; trading controls and sideways scrolling are not intercepted.
 */
export function installWorkspaceWheel(workspace, getStyle = el => getComputedStyle(el)) {
  if (!workspace) return {destroy() {}};

  function onWheel(event) {
    if (event.defaultPrevented || !event.cancelable || event.ctrlKey || event.metaKey || event.shiftKey ||
        !event.deltaY || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;

    let target = event.target?.nodeType === 1 ? event.target : event.target?.parentElement;
    if (!target || (target !== workspace && !workspace.contains(target))) return;
    // Native dropdowns and text editors must retain their own wheel behavior.
    if (target.closest?.('select, textarea, [contenteditable="true"]')) return;

    const delta = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? workspace.clientHeight : 1);
    // Let a nested scrollable panel consume wheel input while it has room.
    for (let element = target; element && element !== workspace; element = element.parentElement) {
      const overflowY = getStyle(element)?.overflowY;
      if (!['auto', 'scroll'].includes(overflowY) || element.scrollHeight <= element.clientHeight + 1) continue;
      const remaining = element.scrollHeight - element.clientHeight;
      if (delta > 0 ? element.scrollTop < remaining - 1 : element.scrollTop > 1) return;
    }
    // Every other point inside the tab scrolls the common workspace, including
    // cards, backgrounds, and exhausted inner scroll areas.
    if (workspace.scrollHeight <= workspace.clientHeight + 1) return;

    const next = Math.max(0, Math.min(workspace.scrollHeight - workspace.clientHeight, workspace.scrollTop + delta));
    if (next === workspace.scrollTop) return;
    event.preventDefault();
    workspace.scrollTop = next;
  }

  workspace.addEventListener('wheel', onWheel, {capture: true, passive: false});
  return {destroy() {workspace.removeEventListener('wheel', onWheel, true);}};
}
