'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..','..');
const ui=path.join(root,'electron_ui');
const {developmentHtml}=require('../scripts/dev-csp.cjs');
const read=name=>fs.readFileSync(path.join(root,name),'utf8');

test('dev Vite injects CSS without disabling release CSP',()=>{
  const releaseHtml=read('electron_ui/index.html');
  const devHtml=developmentHtml(releaseHtml);
  assert.match(releaseHtml,/style-src 'self';/);
  assert.doesNotMatch(releaseHtml,/unsafe-inline/);
  assert.match(devHtml,/style-src 'self' 'unsafe-inline';/);
  assert.match(devHtml,/connect-src 'self' ws:\/\/127\.0\.0\.1:5173;/);
  assert.match(releaseHtml,/connect-src 'self';/);
  assert.match(read('electron_ui/vite.config.js'),/apply: 'serve'/);
  assert.match(read('electron_ui/vite.config.js'),/transformIndexHtml: devCsp\.developmentHtml/);
  assert.match(read('electron_ui/native/main.cjs'),/!app\.isPackaged && process\.env\.TENNO_VITE_DEV_SERVER/);
});

test('dependency setup uses npm install with clear failures, not an incompatible lockfile',()=>{
  const dev=read('RUN_UI_DEV_WINDOWS.cmd');
  const build=read('tenno_windows_builder.py');
  assert.match(dev,/call npm install --no-audit --no-fund --prefer-offline/);
  assert.match(dev,/if errorlevel 1 goto :error/);
  assert.match(build,/'install', '--no-audit', '--no-fund', '--prefer-offline'/);
  assert.doesNotMatch(build,/npm ci/);
  assert.match(read('BUILD_ELECTRON_WINDOWS.cmd'),/set "RESULT=%ERRORLEVEL%"/);
});

test('current V4 UI assets are unchanged and NSIS installer is configured',()=>{
  const pkg=JSON.parse(read('electron_ui/package.json'));
  const vite=read('electron_ui/vite.config.js');
  assert.match(vite,/base: '\.\/'/);
  assert.match(vite,/outDir: 'dist'/);
  assert.equal(pkg.build.compression,'maximum');
  assert.deepEqual(pkg.build.win.target,['nsis']);
  for(const file of ['src/App.svelte','src/theme.css']){
    assert.ok(fs.statSync(path.join(ui,file)).size>100);
  }
});
