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

test('source launcher handles runtime dependencies and failures',()=>{
  const dev=read('RUN_UI_DEV_WINDOWS.cmd');
  assert.match(dev,/call npm install --no-audit --no-fund --prefer-offline/);
  assert.match(dev,/if errorlevel 1 goto :error/);
  assert.match(dev,/-m pip install -r requirements.txt/);
  assert.match(dev,/pytesseract, winotify/);
  assert.match(dev,/TENNO_PYTHON=%PY_EXE%/);
  assert.match(dev,/if \/i "%~1"=="--dev" goto :dev/);
  assert.match(dev,/set "TENNO_VITE_DEV_SERVER="/);
  assert.match(dev,/node scripts\\source-launcher\.cjs --build-only/);
  assert.match(dev,/node_modules\\electron\\dist\\electron\.exe" \./);
  assert.match(dev,/node scripts\\dev-launcher\.cjs/);
  assert.ok(dev.indexOf('source-launcher.cjs --build-only')<dev.search(/^:dev\r?$/m));
  assert.match(dev,/exit \/b 1/);
  assert.match(read('scripts/CHECK_WINDOWS.cmd'),/scripts\\check_source\.py/);
});

test('source launch and renderer build remain available without installer machinery',()=>{
  const pkg=JSON.parse(read('electron_ui/package.json'));
  const vite=read('electron_ui/vite.config.js');
  const main=read('electron_ui/native/main.cjs');
  assert.match(vite,/base: '\.\/'/);
  assert.match(vite,/outDir: 'dist'/);
  assert.match(vite,/input: \['index\.html', 'game-guide\.html', 'trade-desk\.html'\]/);
  assert.match(main,/mainWindow\.loadFile\(/);
  assert.match(pkg.scripts['dev:desktop'],/dev-launcher\.cjs/);
  assert.match(pkg.scripts.start,/node scripts\/source-launcher\.cjs/);
  assert.equal(pkg.build,undefined);
  assert.equal(pkg.devDependencies['electron-builder'],undefined);
  assert.ok(!Object.keys(pkg.scripts).some(s=>/^(pack|dist):/.test(s)));
  for(const removed of ['BUILD_ELECTRON_WINDOWS.cmd','RUN_PORTABLE_WINDOWS.cmd','tenno_windows_builder.py','.github/workflows/windows-installer.yml']){
    assert.ok(!fs.existsSync(path.join(root,removed)), removed);
  }
  assert.deepEqual(fs.readdirSync(root).filter(name=>/\.cmd$/i.test(name)),['RUN_UI_DEV_WINDOWS.cmd']);
  for(const file of ['src/App.svelte','src/theme.css','game-guide.html','trade-desk.html','build/tenno_trade.ico']){
    assert.ok(fs.statSync(path.join(ui,file)).size>100);
  }
});

test('CMD offers a bounded explicit retry and keeps the user profile',()=>{
  const dev=read('RUN_UI_DEV_WINDOWS.cmd');
  assert.match(dev,/--repair" goto :deps/);
  assert.match(dev,/choice .*RQ/);
  assert.match(dev,/if not errorlevel 2 if errorlevel 1 goto :retry/);
  assert.doesNotMatch(dev,/^\s*(?:rd|del|rmdir)\s/im);
});
