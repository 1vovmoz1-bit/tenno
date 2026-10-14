/**
 * Route wheel rotation to the only page scroll root in every tab.
 * Does not handle middle-button presses or horizontal panning.
 */
export function installWorkspaceWheel(workspace) {
  if (!workspace) return {destroy() {}};
  const doc = workspace.ownerDocument;
  const root = workspace.closest('.shell');

  function wheel(event) {
    if (!event.deltaY || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const path = event.composedPath?.() || [];
    const target = path.find(node => node?.nodeType === 1) || event.target;
    if (!target || !root?.contains(target)) return;
    if (target.closest?.('.sidebar, [role="dialog"], .tenno-item-dialog-backdrop')) return;
    const max = workspace.scrollHeight - workspace.clientHeight;
    if (max <= 0) return;
    const delta = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? workspace.clientHeight : 1);
    workspace.scrollTop = Math.max(0, Math.min(max, workspace.scrollTop + delta));
    if (event.cancelable) event.preventDefault();
  }

  doc.addEventListener('wheel', wheel, {capture:true, passive:false});
  return {destroy() {doc.removeEventListener('wheel', wheel, true);}};
}
