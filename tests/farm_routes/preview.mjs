// node tests/farm_routes/preview.mjs <preview.html> [screenshot.png]
// Windows capture uses the installed Edge. Both outputs are outside the application.
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { resolve, join, delimiter } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const [destination, screenshot] = process.argv.slice(2);
if (!destination) throw new Error('Укажи путь для HTML');
const repo = fileURLToPath(new URL('../../', import.meta.url));
const ui = join(repo, 'electron_ui');
const require = createRequire(join(ui, 'package.json'));
const { build, normalizePath } = await import(pathToFileURL(require.resolve('vite')));
const { svelte } = await import(pathToFileURL(require.resolve('@sveltejs/vite-plugin-svelte')));
const { imageCachePath, imageType } = require('./native/image-cache.cjs');
const cache = process.env.FARM_IMAGE_CACHE || join(process.env.APPDATA || tmpdir(),
  'tenno-trade-desktop', 'cache', 'database-images');
const props = JSON.parse(execFileSync('python', ['-X', 'utf8', 'tests/farm_routes/fixture.py'], {
  cwd: repo, env: { ...process.env, PYTHONPATH: [repo, process.env.PYTHONPATH].filter(Boolean).join(delimiter) },
}));
const images = {};
for (const {image} of props.data.items) {
  if (!image) continue;
  const path = imageCachePath(cache, image);
  if (existsSync(path)) images[image] = 'data:' + imageType(image) + ';base64,' + readFileSync(path).toString('base64');
}

const entry = normalizePath(join(ui, 'farm-preview.mjs'));
const [{ output }] = await build({
  configFile: false, root: ui, publicDir: false,
  resolve: { alias: { '/wukong': normalizePath(join(ui, 'public/wukong')) } },
  plugins: [svelte(), {
    name: 'farm-preview',
    resolveId(id) { if (id === entry) return entry; },
    load(id) {
      if (id !== entry) return;
      return `
        import { mount } from 'svelte';
        import './src/fonts/manrope.css';
        import './src/theme.css';
        import FarmRoutes from './src/features/farm-routes/FarmRoutes.svelte';
        mount(FarmRoutes, {target: document.body, props: ${JSON.stringify(props)}});
      `;
    },
    // Standalone browsers have no Electron image protocol. Keep the key validation.
    transform(code, id) {
      if (id.endsWith('/src/catalog-search.mjs')) {
        return code.replace('function catalogImage(', 'function originalImage(') +
          `\nconst art = ${JSON.stringify(images)};
            export const catalogImage = key => originalImage(key) && (art[key] || '');`;
      }
    },
  }],
  build: { write: false, lib: { entry, name: 'FarmPreview', formats: ['iife'] } },
});
const css = output.find(part => part.fileName.endsWith('.css')).source;
const code = output.find(part => part.isEntry).code.replace(/<\/script/gi, '<\\/script');
const icon = readFileSync(join(ui, 'public/wukong/ui/platinum.png')).toString('base64');
const html = `<!doctype html><html lang="ru"><meta charset="utf-8"><title>Маршруты фарма</title>
<style>${css}html,body{height:100%;margin:0}</style><body><script>${code}</script></body></html>`;
writeFileSync(destination, html.replaceAll('./wukong/ui/platinum.png', 'data:image/png;base64,' + icon));
if (screenshot) {
  const edge = [process.env['ProgramFiles(x86)'], process.env.ProgramFiles, process.env.LOCALAPPDATA]
    .filter(Boolean).map(base => join(base, 'Microsoft/Edge/Application/msedge.exe')).find(existsSync);
  if (!edge) throw new Error('Для снимка требуется Microsoft Edge на Windows');
  const profile = mkdtempSync(join(tmpdir(), 'farm-preview-'));
  try {
    execFileSync(edge, ['--headless', '--disable-gpu', '--no-first-run', '--window-size=1480,890',
      '--virtual-time-budget=2000', '--user-data-dir=' + profile,
      '--screenshot=' + resolve(screenshot), pathToFileURL(resolve(destination)).href]);
  } finally {
    rmSync(profile, { recursive: true, force: true, maxRetries: 3 });
  }
}
