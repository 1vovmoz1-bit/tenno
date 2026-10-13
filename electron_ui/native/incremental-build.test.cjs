'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..','..');
const pkg=require('../package.json');
const read=p=>fs.readFileSync(path.join(root,p),'utf8');
test('Windows package commands use the checked optional native configuration',()=>{
  assert.match(pkg.scripts['dev:desktop'],/dev-launcher/);
  assert.match(pkg.scripts['pack:dir'],/electron-builder --config electron-builder\.config\.cjs --win --dir --x64/);
  assert.match(pkg.scripts['pack:portable'],/electron-builder --config electron-builder\.config\.cjs --win portable --x64/);
  assert.match(read('RUN_UI_DEV_WINDOWS.cmd'),/dev-launcher/);
  assert.match(read('BUILD_ELECTRON_WINDOWS.cmd'),/tenno_windows_builder\.py/);
  assert.equal(fs.existsSync(path.join(root,'BUILD_ELECTRON_TEST_WINDOWS.cmd')),false);
  assert.equal(fs.existsSync(path.join(root,'RUN_ELECTRON_WINDOWS.cmd')),false);
});
test('build caches, logs and preserves old EXE on failure',()=>{
  const builder=read('tenno_windows_builder.py');
  for(const s of ['ELECTRON_CACHE','ELECTRON_BUILDER_CACHE','npm_config_cache',
    'frontend_build_cache.py','backend_build_cache.py','TENNO_BUILD_FAST',
    'release_stage','os.replace(candidate,final)','build_logs'])assert.ok(builder.includes(s),s);
  assert.equal(pkg.build.compression,'maximum');
  assert.equal(pkg.build.win.signExecutable,false);
  assert.equal(pkg.build.win.artifactName,'TENNO_TRADE_PORTABLE.${ext}');
});
test('development Vite is enabled only for un-packaged Electron',()=>{
  const main=read('electron_ui/native/main.cjs');
  assert.match(main,/!app\.isPackaged && process\.env\.TENNO_VITE_DEV_SERVER/);
  assert.match(main,/mainWindow\.loadFile\(/);
});
