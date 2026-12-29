import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import devCsp from './scripts/dev-csp.cjs';

// Development only. Never weaken the CSP of the built renderer.
const viteStyleHmr = {
  name: 'tenno-vite-style-hmr-csp',
  apply: 'serve',
  transformIndexHtml: devCsp.developmentHtml,
};
export default defineConfig({
  plugins: [svelte(), viteStyleHmr],
  base: './',
  build: {outDir: 'dist', emptyOutDir: true, rollupOptions: {input: ['index.html', 'game-guide.html', 'trade-desk.html']}},
});
