/**
 * Temporary opt-in wheel diagnostics. Ctrl+Shift+D toggles the trace panel.
 * Existing scrolling logic is untouched. Remove after identifying the cause.
 */
export function installWorkspaceWheel(workspace) {
  if (!workspace) return {destroy() {}};
  const doc = workspace.ownerDocument;
  const view = doc.defaultView;
  const receiver = view || workspace;
  let panel = null;
  let count = 0;
  let captured = 0;
  let last = 'Ожидание прокрутки';
  let nativeCount = 0;
  const unsubscribeNative = view?.tenno?.onNativeWheel?.(value => {
    nativeCount = Number(value?.count) || 0;
    render();
  });
  const getTarget = event => {
    const target = event.target;
    return target?.nodeType === 1 ? target : target?.parentElement;
  };
  function render() {
    if (!panel) return;
    panel.textContent = 'КОЛЁСИКО · диагностика (Ctrl+Shift+D)\n' +
      'DOM: ' + count + ' / внутри страницы: ' + captured +
      ' / Electron: ' + nativeCount + '\n' +
      'workspace scrollTop: ' + Math.round(workspace.scrollTop) + ' / ' +
      Math.round(Math.max(0, workspace.scrollHeight - workspace.clientHeight)) + '\n' + last;
  }
  function onWheel(event) {
    if (panel) {
      count++;
      const rect = workspace.getBoundingClientRect();
      const inside = event.clientX >= rect.left && event.clientX <= rect.right &&
        event.clientY >= rect.top && event.clientY <= rect.bottom;
      if (inside) captured++;
      const target = getTarget(event);
      const nativeScroller = target?.closest?.('.workspace, .ux-table-scroll, .table-scroll, .ux-card-grid, .ux-context-panel, .overview-order-body');
      last = 'deltaY: ' + Math.round(event.deltaY) +
        ' · cancelable: ' + event.cancelable +
        ' · defaultPrevented: ' + event.defaultPrevented +
        '\nпод курсором: ' + (target?.className?.baseVal || target?.className || target?.tagName || 'неизвестно').toString().slice(0,58) +
        '\nскролл-контейнер: ' + (nativeScroller?.className || 'не обнаружен');
      render();
    }
    if (!event.deltaY || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const target = event.target;
    if (target?.closest?.('.sidebar, [role="dialog"], .tenno-item-dialog-backdrop')) return;
    const bounds = workspace.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right ||
        event.clientY < bounds.top || event.clientY > bounds.bottom) return;
    const max = workspace.scrollHeight - workspace.clientHeight;
    if (max <= 0) return;
    const pixels = event.deltaY * (event.deltaMode === 1 ? 48 : event.deltaMode === 2 ? workspace.clientHeight : 2.5);
    const next = Math.max(0, Math.min(max, workspace.scrollTop + pixels));
    if (event.cancelable) event.preventDefault();
    workspace.scrollTop = next;
    render();
  }
  function onKey(event) {
    if (!(event.ctrlKey && event.shiftKey && event.code === 'KeyD')) return;
    event.preventDefault();
    if (panel) {panel.remove(); panel = null; return;}
    panel = doc.createElement('pre');
    panel.style.cssText = 'position:fixed;bottom:48px;right:18px;z-index:2147483647;' +
      'max-width:470px;white-space:pre-wrap;pointer-events:none;padding:12px 16px;' +
      'border:1px solid #dda96b;border-radius:5px;background:#08121bef;' +
      'color:#ffe0a5;font:12px/1.5 Consolas,monospace;box-shadow:0 5px 20px #0009';
    doc.body.append(panel);
    render();
  }
  receiver.addEventListener('wheel', onWheel, {capture:true, passive:false});
  doc.addEventListener('keydown', onKey, true);
  return {destroy() {
    receiver.removeEventListener('wheel', onWheel, true);
    doc.removeEventListener('keydown', onKey, true);
    panel?.remove();
    unsubscribeNative?.();
  }};
}
