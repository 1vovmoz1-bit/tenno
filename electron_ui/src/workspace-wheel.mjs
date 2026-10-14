/**
 * Scroll the whole active tab with the mouse wheel, regardless of which
 * card or nested panel the pointer is over. Do not handle middle-button drag.
 */
export function installWorkspaceWheel(workspace) {
  if (!workspace) return {destroy() {}};

  function onWheel(event) {
    if (event.defaultPrevented || !event.cancelable || event.ctrlKey || event.metaKey ||
        event.shiftKey || !event.deltaY || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;

    const target = event.target?.nodeType === 1 ? event.target : event.target?.parentElement;
    if (!target || (target !== workspace && !workspace.contains(target))) return;
    if (target.closest?.('select, textarea, [contenteditable="true"]')) return;

    const factor = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? workspace.clientHeight : 1;
    const maximum = Math.max(0, workspace.scrollHeight - workspace.clientHeight);
    if (maximum === 0) return;
    const next = Math.max(0, Math.min(maximum, workspace.scrollTop + event.deltaY * factor));

    // Prevent nested tables and Chromium from consuming the wheel movement.
    event.preventDefault();
    workspace.scrollTop = next;
  }

  workspace.addEventListener('wheel', onWheel, {capture: true, passive: false});
  return {destroy() {workspace.removeEventListener('wheel', onWheel, true);}};
}
