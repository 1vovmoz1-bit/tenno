/**
 * Consistent vertical wheel scrolling for every Tenno Trade tab.
 * Route wheel input from the whole application content area to the shared
 * workspace; fixed navigation and modal dialogs are excluded.
 */
export function installWorkspaceWheel(workspace) {
  if (!workspace) return {destroy() {}};

  const doc = workspace.ownerDocument;
  const page = workspace.closest('.shell');
  const listenerTarget = doc || workspace;

  function onWheel(event) {
    if (!event.cancelable || event.ctrlKey || event.metaKey || event.shiftKey ||
        !event.deltaY || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;

    const target = event.target?.nodeType === 1 ? event.target : event.target?.parentElement;
    if (!target || !page?.contains(target)) return;
    if (target.closest?.('.sidebar, [role="dialog"], select, textarea, [contenteditable="true"]')) return;

    // Capture from the document, even above decorative overlays or nested
    // panels. Every tab uses the same vertical scroll container.
    const maxY = Math.max(0, workspace.scrollHeight - workspace.clientHeight);
    if (maxY <= 0) return;
    const factor = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? workspace.clientHeight : 1;
    const next = Math.max(0, Math.min(maxY, workspace.scrollTop + event.deltaY * factor));
    event.preventDefault();
    workspace.scrollTop = next;
  }

  listenerTarget.addEventListener('wheel', onWheel, {capture: true, passive: false});
  return {destroy() {listenerTarget.removeEventListener('wheel', onWheel, true);}};
}
