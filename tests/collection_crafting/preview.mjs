import { execFileSync } from 'node:child_process';
import { readFile, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { delimiter, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const repo = fileURLToPath(new URL('../../', import.meta.url));
const ui = join(repo, 'electron_ui');
const preview = join(repo, 'tests', 'collection_crafting');
const requireUi = createRequire(join(ui, 'package.json'));
const { build } = await import(pathToFileURL(requireUi.resolve('vite')));
const { svelte } = await import(pathToFileURL(requireUi.resolve('@sveltejs/vite-plugin-svelte')));

const fixture = execFileSync('python', ['-X', 'utf8', join(preview, 'fixture.py')], {
  cwd: repo,
  env: { ...process.env, PYTHONPATH: [repo, process.env.PYTHONPATH].filter(Boolean).join(delimiter) },
  encoding: 'utf8',
});

const [{ output }] = await build({
  configFile: false,
  root: ui,
  publicDir: false,
  plugins: [svelte()],
  resolve: {
    dedupe: ['svelte'],
    alias: { '/wukong': join(ui, 'public', 'wukong') },
  },
  define: { __COLLECTION_PREVIEW_FIXTURE__: JSON.stringify(JSON.parse(fixture)) },
  build: {
    write: false,
    lib: { entry: join(preview, 'preview-entry.mjs'), name: 'CollectionPreview', formats: ['iife'] },
  },
});

const script = output.find(part => part.type === 'chunk' && part.isEntry).code;
const css = output.filter(part => part.fileName.endsWith('.css')).map(part => part.source).join('\n');
const template = await readFile(join(preview, 'index.html'), 'utf8');
const html = template
  .replace('<!-- component styles -->', () => `<style>${css}</style>`)
  .replace('<!-- component script -->', () => `<script>${script.replace(/<\/script/gi, '<\\/script')}</script>`);

if (process.argv.length === 4 && process.argv[2] === '--export') {
  const destination = resolve(process.argv[3]);
  await writeFile(destination, html, 'utf8');
  console.log(destination);
} else if (process.argv.length === 2) {
  const server = createServer((request, response) => {
    if (request.url !== '/' || !['HEAD', 'GET'].includes(request.method)) {
      response.writeHead(404).end();
      return;
    }
    response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
    response.end(request.method === 'HEAD' ? undefined : html);
  });
  server.listen(4177, '127.0.0.1', () => console.log('Предпросмотр — http://127.0.0.1:4177/'));
} else {
  throw new Error('Использование: node tests/collection_crafting/preview.mjs [--export <файл.html>]');
}
