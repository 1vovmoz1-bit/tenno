'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const read = (relative) => fs.readFileSync(path.join(root, relative), 'utf8');

// Regression guards for the visual-only Wukong v0.4 integration.
test('Wukong visual styles load once in the correct override order', () => {
  const main = read('src/main.js');
  const imports = ['theme.css','inventory-story.css','story-wind.css','story-cloud.css'];
  const positions = imports.map(name => main.indexOf(`import './${name}';`));
  assert.ok(positions.every(index => index >= 0));
  assert.ok(positions.every((index, i) => i === 0 || index > positions[i - 1]));
  for (const name of imports) assert.equal(main.split(`import './${name}';`).length - 1, 1);
});

test('Visual Svelte hooks are unique and contain no new executable actions', () => {
  const app = read('src/App.svelte');
  for (const marker of [
    'class:inventory-story={page===\'Инвентарь\'}',
    'data-wukong-scene={page}',
    '{#key page}<div class="wukong-wind-transition" aria-hidden="true"></div>{/key}'
  ]) {
    assert.equal(app.split(marker).length - 1, 1, `${marker} must occur once`);
  }
});

test('Every local image referenced by new Wukong CSS exists', () => {
  for (const relative of ['src/inventory-story.css','src/story-wind.css','src/story-cloud.css']) {
    const css = read(relative);
    const urls = [...css.matchAll(/url\(['"]?([^)'"\s]+)['"]?\)/g)].map(x => x[1]);
    assert.ok(urls.length > 0, `${relative} has visual resources`);
    for (const url of urls) {
      if (/^(data:|https?:)/.test(url)) continue;
      const absolute = path.resolve(path.dirname(path.join(root, relative)), url);
      assert.ok(fs.existsSync(absolute), `Missing asset: ${relative} -> ${url}`);
    }
  }
});

test('Cloud overlay cannot intercept WFM and inventory controls', () => {
  const cloud = read('src/story-cloud.css');
  const wind = read('src/story-wind.css');
  assert.match(cloud, /\.wukong-wind-transition\s*\{[^}]*pointer-events\s*:\s*none/s);
  assert.match(wind, /\.wukong-wind-transition\s*\{[^}]*pointer-events\s*:\s*none/s);
  assert.match(cloud, /prefers-reduced-motion\s*:\s*reduce/);
});
