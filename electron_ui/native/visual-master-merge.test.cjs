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

test('CSS loads public art by its canonical URL without bundling it twice', () => {
  const sources = fs.readdirSync(path.join(root, 'src')).filter(name => name.endsWith('.css'));
  const visualLayers = new Set(['inventory-story.css','story-wind.css','story-cloud.css']);
  for (const name of sources) {
    const css = read('src/' + name);
    let art = 0;
    for (const [,url] of css.matchAll(/url\(['"]?([^)'"\s]+)['"]?\)/g)) {
      if (/^(data:|https?:|#)/.test(url)) continue;
      assert.doesNotMatch(url, /(?:^|\/)public\//, name + ': reference public files by their root-relative URL');
      const absolute = url.startsWith('/') ? path.join(root, 'public', url.slice(1)) : path.resolve(root, 'src', url);
      assert.ok(fs.statSync(absolute).isFile(), name + ': ' + url);
      if (url.startsWith('/wukong/')) art++;
    }
    if (visualLayers.has(name)) assert.ok(art > 0, name + ': Wukong artwork is still present');
  }
});

test('Cloud overlay cannot intercept WFM and inventory controls', () => {
  const cloud = read('src/story-cloud.css');
  const wind = read('src/story-wind.css');
  assert.match(cloud, /\.wukong-wind-transition\s*\{[^}]*pointer-events\s*:\s*none/s);
  assert.match(wind, /\.wukong-wind-transition\s*\{[^}]*pointer-events\s*:\s*none/s);
  assert.match(cloud, /prefers-reduced-motion\s*:\s*reduce/);
});
