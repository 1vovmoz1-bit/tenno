// From the repository root: node tests/relic_planner_v2/preview.mjs [port]
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const packageUrl = new URL('../../electron_ui/package.json', import.meta.url);
const uiRoot = path.dirname(fileURLToPath(packageUrl));
const requireUi = createRequire(packageUrl);
const { build, normalizePath } = await import(pathToFileURL(requireUi.resolve('vite')));
const { svelte } = await import(pathToFileURL(requireUi.resolve('@sveltejs/vite-plugin-svelte')));

const entry = normalizePath(path.join(uiRoot, 'relic-preview-entry.mjs'));
const fixture = normalizePath(fileURLToPath(new URL('./fixture.mjs', import.meta.url)));
const bundle = await build({
  configFile: false,
  root: uiRoot,
  publicDir: false,
  logLevel: 'warn',
  resolve: { alias: { '/wukong': normalizePath(path.join(uiRoot, 'public/wukong')) } },
  plugins: [
    svelte({ configFile: false }),
    {
      name: 'relic-preview',
      resolveId(id) {
        if (id === entry) return entry;
        if (id === 'virtual:relic-fixture') return fixture;
      },
      load(id) {
        if (id === entry) return `
          import { mount } from 'svelte';
          import RelicPlanner from '/src/features/relic-planner-v2/RelicPlanner.svelte';
          import { previewProps } from 'virtual:relic-fixture';
          mount(RelicPlanner, {
            target: document.body,
            props: previewProps(new URLSearchParams(location.search).get('case')),
          });
        `;
      },
    },
  ],
  build: {
    write: false,
    rollupOptions: { input: entry },
  },
});

const types = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.webp': 'image/webp',
  '.woff2': 'font/woff2',
};
const files = new Map();
files.set('/preview.css', { type: types['.css'], content: 'html,body{margin:0;min-height:100vh;background:#070f14}' });
const styles = ['<link rel="stylesheet" href="/preview.css">'];
let script;
for (const item of bundle.output) {
  const name = '/' + item.fileName;
  const content = item.type === 'chunk' ? item.code : item.source;
  files.set(name, { type: types[path.extname(name)], content });
  if (item.type === 'chunk' && item.isEntry) script = name;
  if (name.endsWith('.css')) styles.push(`<link rel="stylesheet" href="${name}">`);

  // Svelte markup can also use literal public URLs outside Vite's asset imports.
  if (typeof content !== 'string') continue;
  const references = content.matchAll(/\/wukong\/(?:[\w-]+\/)*[\w.-]+\.(?:png|webp|svg|woff2)\b/g);
  for (const [url] of references) {
    if (!files.has(url)) {
      files.set(url, { type: types[path.extname(url)], content: await readFile(path.join(uiRoot, 'public', url)) });
    }
  }
}

files.set('/', {
  type: types['.html'],
  content: `<!doctype html><html lang="ru"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tenno Trade · Планировщик реликвий</title>
${styles.join('\n')}</head><body><script type="module" src="${script}"></script></body></html>`,
});

const port = Number(process.argv[2] ?? 4178);
const server = createServer((request, response) => {
  const file = files.get(request.url.split('?', 1)[0]);
  if (!file || !['HEAD', 'GET'].includes(request.method)) {
    response.writeHead(file ? 405 : 404).end();
    return;
  }
  response.writeHead(200, {
    'Content-Type': file.type ?? 'application/octet-stream',
    'X-Content-Type-Options': 'nosniff',
    'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self' data:",
  });
  response.end(request.method === 'HEAD' ? undefined : file.content);
});
server.listen(port, '127.0.0.1', () => {
  console.log(`http://127.0.0.1:${server.address().port}/`);
});
