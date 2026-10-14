/**
 * Let Chromium handle vertical wheel scrolling natively.
 *
 * The shared .workspace already has overflow-y: auto. Previous listeners
 * intercepted wheel events in capture phase and prevented their default
 * behavior, which could block scrolling across all tabs.
 *
 * Keep this interface for App.svelte mount/unmount compatibility.
 */
export function installWorkspaceWheel() {
  return {destroy() {}};
}
