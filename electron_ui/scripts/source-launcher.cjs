'use strict';
// The normal source app uses the same static renderer as a production build.
// Build tools exit before Electron starts; Vite serve is explicitly opt-in.
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const {spawn,spawnSync}=require('node:child_process');

// Vite derives its root from cwd but resolves HTML entries to real paths.
// Windows 8.3 usernames / junctions must not turn index.html into ../../...
const ROOT=fs.realpathSync.native(path.resolve(__dirname,'..'));
const ENTRYPOINTS=['index.html','game-guide.html','trade-desk.html'];
const STAMP='.tenno-source-build.json';
const SCHEMA=1;

function productionEnvironment(env=process.env){
  const next={...env};
  for(const key of Object.keys(next))if(key.toUpperCase()==='TENNO_VITE_DEV_SERVER')delete next[key];
  return next;
}

function treeFiles(root,relative){
  const directory=path.join(root,relative);
  return fs.readdirSync(directory,{withFileTypes:true}).flatMap(entry=>{
    const child=[relative,entry.name].filter(Boolean).join('/');
    if(entry.isDirectory())return treeFiles(root,child);
    if(entry.isFile())return [child];
    // Unexpected indirection must not silently escape the cache signature.
    throw new Error('Unsupported renderer input: '+child);
  });
}

function fingerprint(root,files,context=[]){
  const hash=crypto.createHash('sha256');
  hash.update(JSON.stringify(context));
  for(const name of files.slice().sort()){
    const data=fs.readFileSync(path.join(root,name));
    hash.update(JSON.stringify([name,data.length]));
    hash.update(data);
  }
  return hash.digest('hex');
}

function sourceSignature(root){
  const required=[...ENTRYPOINTS,'package.json','package-lock.json','vite.config.js','scripts/dev-csp.cjs'];
  const optional=fs.readdirSync(root).filter(name=>
    ['.env','.env.local','.env.production','.env.production.local'].includes(name) ||
    /^(?:svelte|postcss|tailwind)\.config\.(?:js|cjs|mjs|ts)$/.test(name) ||
    /^(?:tsconfig|jsconfig)\.json$/.test(name)
  );
  // Vite sources/assets/config and lockfile, not mutable profile/backend files.
  // Include Vite build variables without logging their contents.
  const exposedEnv=Object.entries(process.env).filter(([key])=>key.startsWith('VITE_')).sort();
  return fingerprint(root,[...required,...optional,...treeFiles(root,'src'),...treeFiles(root,'public')],
    [SCHEMA,process.versions.node,process.platform,process.arch,exposedEnv]);
}

function outputSignature(root){
  const dist=path.join(root,'dist');
  for(const name of ENTRYPOINTS){
    const file=path.join(dist,name);
    if(!fs.existsSync(file)||!fs.statSync(file).isFile()||!fs.statSync(file).size)
      throw new Error('Missing built renderer entrypoint: '+name);
  }
  // Also catch a deleted/corrupted referenced JS, CSS or public asset.
  return fingerprint(dist,treeFiles(dist,'').filter(name=>name!==STAMP));
}

function upToDate(root,source){
  try{
    const stamp=JSON.parse(fs.readFileSync(path.join(root,'dist',STAMP),'utf8'));
    return stamp.schema===SCHEMA && stamp.source===source && stamp.output===outputSignature(root);
  }catch{return false;}
}

function withBuildLock(root,work){
  // Separate from dist (Vite empties dist), and shared by source launchers in
  // this checkout only. Don't race two Vite builds into the same output.
  const lock=path.join(root,'.tenno-source-build.lock');
  const acquire=()=>fs.openSync(lock,'wx');
  let fd;
  try{fd=acquire();}
  catch(error){
    if(error.code!=='EEXIST')throw error;
    let owner;
    try{owner=Number(fs.readFileSync(lock,'utf8'));}catch{}
    let gone=false;
    if(Number.isSafeInteger(owner)&&owner>0){
      try{process.kill(owner,0);}
      catch(e){gone=e.code==='ESRCH';}
    }
    if(!gone)throw new Error('Another source renderer build is running. Retry after it completes.');
    // Recover a lock left by an interrupted launcher.
    if(Number(fs.readFileSync(lock,'utf8'))!==owner)
      throw new Error('Another source renderer build is running. Retry after it completes.');
    fs.unlinkSync(lock);
    fd=acquire();
  }
  try{
    fs.writeFileSync(fd,String(process.pid));
    fs.closeSync(fd);fd=null;
    return work();
  }finally{
    if(fd!==null)fs.closeSync(fd);
    fs.unlinkSync(lock);
  }
}

function buildRenderer(root){
  const vite=path.join(root,'node_modules','vite','bin','vite.js');
  const env=productionEnvironment();
  for(const key of Object.keys(env))if(key.toUpperCase()==='NODE_ENV')delete env[key];
  env.NODE_ENV='production';
  const result=spawnSync(process.execPath,[vite,'build','--mode','production'],{
    cwd:root,stdio:'inherit',env,windowsHide:true
  });
  if(result.error)throw result.error;
  if(result.status!==0)throw new Error('Vite production build failed ('+(result.status??result.signal)+')');
}

function ensureRenderer(root=ROOT,{build=buildRenderer,log=console.log}={}){
  root=fs.realpathSync.native(root);
  return withBuildLock(root,()=>{
    const source=sourceSignature(root);
    if(upToDate(root,source)){
      log('TENNO TRADE: production renderer is current.');
      return false;
    }
    log('TENNO TRADE: building production renderer (first launch or changed sources).');
    const stamp=path.join(root,'dist',STAMP);
    // Never mark stale/partially generated files as good after a failed build.
    fs.rmSync(stamp,{force:true});
    build(root); // synchronous: no Vite process survives into application launch
    if(sourceSignature(root)!==source)
      throw new Error('Renderer sources changed while building. Run the launcher again.');
    const output=outputSignature(root);
    const temporary=stamp+'.tmp';
    fs.writeFileSync(temporary,JSON.stringify({schema:SCHEMA,source,output}));
    fs.renameSync(temporary,stamp);
    return true;
  });
}

function launch(){
  const argv=process.argv.slice(2);
  if(argv.some(arg=>arg!=='--build-only'))throw new Error('Usage: source-launcher.cjs [--build-only]');
  ensureRenderer();
  // Used by the Windows double-click launcher; it starts Electron directly so
  // even this Node launcher isn't retained while the app runs.
  if(argv.includes('--build-only'))return;
  const desktop=spawn(require('electron'),['.'],{
    cwd:ROOT,stdio:'inherit',env:productionEnvironment(),windowsHide:false
  });
  const stop=()=>{if(desktop.exitCode===null)desktop.kill();};
  process.once('SIGINT',stop);
  process.once('SIGTERM',stop);
  desktop.on('error',error=>{
    console.error('TENNO TRADE source startup:',error.message);process.exitCode=1;
  });
  desktop.once('exit',code=>{
    process.removeListener('SIGINT',stop);process.removeListener('SIGTERM',stop);
    process.exitCode=Number.isInteger(code)?code:1;
  });
}

if(require.main===module){
  try{launch();}
  catch(error){console.error('TENNO TRADE source startup:',error.message);process.exitCode=1;}
}
module.exports={ensureRenderer,productionEnvironment};
