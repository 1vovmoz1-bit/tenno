import { mount } from 'svelte';
import CollectionCrafting from '../../electron_ui/src/features/collection-crafting/CollectionCrafting.svelte';
import { createCollectionAdapter } from '../../electron_ui/src/features/collection-crafting/adapter.mjs';

const fixture = __COLLECTION_PREVIEW_FIXTURE__;
let storage = null;
try {
  storage = window.localStorage;
} catch {
  // Sandboxed previews may disable localStorage.
}

const adapter = createCollectionAdapter({
  readItems: async () => fixture.items,
  storage,
  profile: 'preview-07',
});

mount(CollectionCrafting, {
  target: document.getElementById('app'),
  props: { adapter, initialTargets: fixture.targets },
});
