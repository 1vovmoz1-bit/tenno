 'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..','..');
const pkg=require('../package.json');
const read=name=>fs.readFileSync(path.join(root,name),'utf8');
test('Windows installer is staged with retained portable option',()=>{
  assert.deepEqual(pkg.build.win.target,['nsis']);
  assert.equal(pkg.build.win.artifactName,'TENNO_TRADE_PORTABLE.${ext}');
  assert.equal(pkg.build.nsis.oneClick,false);
  assert.equal(pkg.build.nsis.perMachine,false);
  assert.equal(pkg.build.nsis.deleteAppDataOnUninstall,false);
  assert.match(pkg.scripts['pack:portable'],/electron-builder .*--win portable --x64/);
  assert.match(pkg.scripts['dist:portable'],/npm run pack:portable/);
  assert.match(pkg.scripts['dist:win'],/dist:installer/);
  assert.match(pkg.scripts['pack:installer'],/nsis/);
  assert.equal(pkg.build.appId,'app.tennotrade.desktop');
});
test('Windows launcher delegates to logged build and finished EXE launcher checks file',()=>{
  const cmd=read('BUILD_ELECTRON_WINDOWS.cmd');
  const run=read('RUN_PORTABLE_WINDOWS.cmd');
  const build=read('tenno_windows_builder.py');
  assert.match(cmd,/tenno_windows_builder.py/);
  assert.ok(run.includes('electron_ui\\release\\TENNO_TRADE_PORTABLE.exe'));
  assert.match(run,/if not exist "%EXE%" goto :no_exe/);
  assert.match(build,/TENNO_TRADE_PORTABLE.exe/);
  assert.doesNotMatch(build,/electron-builder --win nsis/);
});
test('old non-working command wrappers are removed and only three clear commands remain',()=>{
  const names=fs.readdirSync(root).filter(name=>/\.cmd$/i.test(name)).sort();
  assert.deepEqual(names,['BUILD_ELECTRON_WINDOWS.cmd','RUN_PORTABLE_WINDOWS.cmd','RUN_UI_DEV_WINDOWS.cmd']);
  assert.match(read('tenno_windows_builder.py'),/backend_build_cache.py/);
  assert.match(read('tenno_windows_builder.py'),/frontend_build_cache.py/);
  assert.doesNotMatch(read('tenno_windows_builder.py'),/--clean\b/);
});
