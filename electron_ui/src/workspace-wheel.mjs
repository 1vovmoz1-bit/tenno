/**
 * Scroll the common workspace for wheel events anywhere inside its screen
 * rectangle. This avoids relying on DOM hit-testing through decorative layers.
 */
export function installWorkspaceWheel(workspace) {
  if (!workspace) return {destroy() {}};
  const view = workspace.ownerDocument?.defaultView;
  const receiver = view || workspace;
  function onWheel(event) {
    if (!event.deltaY || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const target = event.target;
    if (target?.closest?.('.sidebar, [role="dialog"], .tenno-item-dialog-backdrop')) return;
    const bounds = workspace.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right ||
        event.clientY < bounds.top || event.clientY > bounds.bottom) return;
    const max = workspace.scrollHeight - workspace.clientHeight;
    if (max <= 0) return;
    // Accelerate wheel rotation; preserve proportional input for touchpads.
    const pixels = event.deltaY * (event.deltaMode === 1 ? 48 : event.deltaMode === 2 ? workspace.clientHeight : 2.5);
    const next = Math.max(0, Math.min(max, workspace.scrollTop + pixels));
    if (event.cancelable) event.preventDefault();
    workspace.scrollTop = next;
  }
  receiver.addEventListener('wheel', onWheel, {capture: true, passive: false});
  return {destroy() {receiver.removeEventListener('wheel', onWheel, true);}};
}
