'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {ensureRenderer,productionEnvironment}=require('../scripts/source-launcher.cjs');

function fixture(t){
  const root=fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(),'tenno-source-')));
  t.after(()=>fs.rmSync(root,{recursive:true,force:true,maxRetries:5,retryDelay:100}));
  const write=(file,contents)=>{
    const target=path.join(root,file);
    fs.mkdirSync(path.dirname(target),{recursive:true});
    fs.writeFileSync(target,contents);
  };
  for(const name of ['package.json','package-lock.json','index.html','game-guide.html','trade-desk.html','vite.config.js','scripts/dev-csp.cjs'])
    write(name,'source '+name);
  write('src/App.svelte','source');
  write('public/icon.svg','icon');
  let builds=0;
  const build=()=>{
    builds++;
    fs.rmSync(path.join(root,'dist'),{recursive:true,force:true});
    write('dist/index.html','built index');
    write('dist/game-guide.html','built guide');
    write('dist/trade-desk.html','built desk');
    write('dist/assets/app.js','built js');
  };
  const ensure=(custom=build)=>ensureRenderer(root,{build:custom,log:()=>{}});
  return {root,write,ensure,build,get builds(){return builds;}};
}
test('first source run builds, later unchanged runs reuse all entrypoints',t=>{
  const f=fixture(t);
  assert.equal(f.ensure(),true);
  assert.equal(f.ensure(),false);
  assert.equal(f.builds,1);
});
test('source changes, additions, deletions and dependency/config changes invalidate',t=>{
  const f=fixture(t);
  assert.equal(f.ensure(),true);
  for(const file of ['src/App.svelte','public/icon.svg','vite.config.js','package-lock.json','game-guide.html','trade-desk.html','scripts/dev-csp.cjs','src/Added.svelte','.env.production','svelte.config.js']){
    f.write(file,'new '+file);
    assert.equal(f.ensure(),true,file);
    assert.equal(f.ensure(),false,file);
  }
  fs.unlinkSync(path.join(f.root,'src/Added.svelte'));
  assert.equal(f.ensure(),true);
});
test('missing overlay or asset, modified bundle and stale metadata never launch stale output',t=>{
  const f=fixture(t);
  f.ensure();
  const outputs=['dist/game-guide.html','dist/trade-desk.html','dist/assets/app.js'];
  for(const file of outputs){
    fs.unlinkSync(path.join(f.root,file));
    assert.equal(f.ensure(),true);
  }
  f.write('dist/index.html','tampered');
  assert.equal(f.ensure(),true);
  assert.equal(f.builds,2+outputs.length);
});
test('failed or incomplete build is not marked fresh; retry builds again',t=>{
  const f=fixture(t);
  f.ensure();f.write('src/App.svelte','changed');
  assert.throws(()=>f.ensure(()=>{throw new Error('compiler failed');}),/compiler failed/);
  assert.equal(f.ensure(),true);
  f.write('src/App.svelte','changed twice');
  assert.throws(()=>f.ensure(()=>{fs.unlinkSync(path.join(f.root,'dist/game-guide.html'));}),/game-guide\.html/);
  assert.equal(f.ensure(),true);
});
test('production launch explicitly removes dev URL and preserves Python/profile env',()=>{
  const inherited={TENNO_VITE_DEV_SERVER:'http://127.0.0.1:5173',TENNO_PYTHON:'py',LOCALAPPDATA:'C:\\profile',OTHER:'keep',tenno_vite_dev_server:'inherited lowercase'};
  assert.deepEqual(productionEnvironment(inherited),{TENNO_PYTHON:'py',LOCALAPPDATA:'C:\\profile',OTHER:'keep'});
  assert.ok(inherited.TENNO_VITE_DEV_SERVER);
});

test('simultaneous launchers cannot build into one dist; dead owner lock is recovered',t=>{
  const f=fixture(t);
  const lock=path.join(f.root,'.tenno-source-build.lock');
  f.write('.tenno-source-build.lock',String(process.pid));
  assert.throws(()=>f.ensure(),/Another source renderer build/);
  assert.equal(f.builds,0);
  assert.equal(fs.readFileSync(lock,'utf8'),String(process.pid));
  const child=require('node:child_process').spawnSync(process.execPath,['-e','']);
  assert.ok(child.pid&&child.status===0);
  f.write('.tenno-source-build.lock',String(child.pid));
  assert.equal(f.ensure(),true);
  assert.ok(!fs.existsSync(lock));
});
test('editing sources during a build never records a misleading freshness stamp',t=>{
  const f=fixture(t);
  assert.throws(()=>f.ensure(()=>{f.build();f.write('src/App.svelte','late edit');}),/changed while building/);
  assert.equal(f.ensure(),true);
  assert.equal(f.ensure(),false);
});

test('same-length changes with restored timestamps still invalidate cache',t=>{
  const f=fixture(t);
  f.ensure();
  const file=path.join(f.root,'src/App.svelte');
  const original=fs.statSync(file);
  f.write('src/App.svelte','SOURCE');
  fs.utimesSync(file,original.atime,original.mtime);
  assert.equal(f.ensure(),true);
});
test('Vite uses a canonical source root instead of an alternate filesystem spelling',t=>{
  const temp=fs.mkdtempSync(path.join(os.tmpdir(),'tenno-root-alias-'));
  t.after(()=>fs.rmSync(temp,{recursive:true,force:true,maxRetries:5,retryDelay:100}));
  const f=fixture(t);
  const alias=path.join(temp,'alias');
  fs.symlinkSync(fs.realpathSync.native(f.root),alias,'junction');
  let buildRoot;
  assert.equal(ensureRenderer(alias,{build:root=>{buildRoot=root;f.build();},log:()=>{}}),true);
  assert.equal(buildRoot,fs.realpathSync.native(f.root));
  assert.equal(f.ensure(),false);

  // The actual Windows CI error is the relative output name computed by
  // vite:build-html when cwd uses a short username and Rollup resolves the
  // HTML entrypoint to the long path. Reproduce the path arithmetic offline.
  const short='C:/Users/RUNNER~1/AppData/Local/Temp/tenno-source-real-2EUzw0';
  const real='C:/Users/runneradmin/AppData/Local/Temp/tenno-source-real-2EUzw0';
  const html=real+'/index.html';
  assert.equal(path.win32.relative(short,html).split(path.win32.sep).join('/'),
    '../../../../../runneradmin/AppData/Local/Temp/tenno-source-real-2EUzw0/index.html');
  assert.equal(path.win32.relative(real,html),'index.html');
});
test('real production build-only CLI builds all entrypoints and exits; next call reuses it',t=>{
  const ui=fs.realpathSync.native(path.resolve(__dirname,'..'));
  if(!fs.existsSync(path.join(ui,'node_modules','vite','bin','vite.js')))return t.skip('Run npm ci first');
  // Keep dependencies and the fixture on the checkout volume, not in a
  // Windows TEMP directory that may use a short (8.3) path alias.
  const root=fs.realpathSync.native(fs.mkdtempSync(path.join(ui,'.tenno-source-real-')));
  t.after(()=>fs.rmSync(root,{recursive:true,force:true,maxRetries:5,retryDelay:100}));
  for(const name of ['package.json','package-lock.json','index.html','game-guide.html','trade-desk.html','vite.config.js','scripts','src','public'])
    fs.cpSync(path.join(ui,name),path.join(root,name),{recursive:true});
  fs.symlinkSync(path.join(ui,'node_modules'),path.join(root,'node_modules'),'junction');
  const child=()=>require('node:child_process').spawnSync(process.execPath,['scripts/source-launcher.cjs','--build-only'],{
    cwd:root,env:{...process.env,TENNO_VITE_DEV_SERVER:'http://127.0.0.1:5173'},encoding:'utf8',timeout:60000
  });
  const first=child();
  assert.equal(first.status,0,first.stderr);
  assert.match(first.stdout,/building production renderer/);
  for(const name of ['index.html','game-guide.html','trade-desk.html']){
    const html=fs.readFileSync(path.join(root,'dist',name),'utf8');
    assert.match(html,/src="\.\/assets\/[^"]+\.js"/);
    assert.doesNotMatch(html,/unsafe-inline|127\.0\.0\.1:5173/);
  }
  const second=child();
  assert.equal(second.status,0,second.stderr);
  assert.match(second.stdout,/production renderer is current/);
  assert.doesNotMatch(second.stdout,/vite .*building|modules transformed/);
});
