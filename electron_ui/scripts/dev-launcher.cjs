'use strict';
// Run Vite and Electron together in development mode, without rebuilding EXE.
const {spawn}=require('node:child_process');
const http=require('node:http');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const endpoint='http://127.0.0.1:5173/';
const vite=path.join(root,'node_modules','vite','bin','vite.js');
const electron=require('electron');
let frontend, desktop, stopping=false;
const delay=ms=>new Promise(done=>setTimeout(done,ms));
function checkServer(){return new Promise(resolve=>{
  const req=http.get(endpoint,res=>{res.resume();resolve(res.statusCode>=200 && res.statusCode<500);});
  req.setTimeout(750,()=>req.destroy());
  req.on('error',()=>resolve(false));
});}
async function waitForVite(){
  for(let i=0;i<80;i++){
    if(stopping || (frontend && frontend.exitCode!==null))return false;
    if(await checkServer())return true;
    await delay(250);
  }
  return false;
}
function stop(){
  if(stopping)return;
  stopping=true;
  if(desktop && desktop.exitCode===null)desktop.kill();
  if(frontend && frontend.exitCode===null)frontend.kill();
}
process.once('SIGINT',stop);
process.once('SIGTERM',stop);
(async()=>{
  frontend=spawn(process.execPath,[vite,'--host','127.0.0.1','--port','5173','--strictPort'],{
    cwd:root,stdio:'inherit',env:process.env,windowsHide:false
  });
  frontend.on('error',error=>console.error('Vite:',error.message));
  if(!(await waitForVite()))throw new Error('Vite dev server failed to start on 127.0.0.1:5173');
  desktop=spawn(electron,['.'],{
    cwd:root,stdio:'inherit',env:{...process.env,TENNO_VITE_DEV_SERVER:'http://127.0.0.1:5173'},windowsHide:false
  });
  desktop.on('error',error=>console.error('Electron:',error.message));
  desktop.once('exit',code=>{stop();process.exitCode=Number.isInteger(code)?code:1;});
})().catch(err=>{console.error('TENNO TRADE dev startup:',err.message);stop();process.exitCode=1;});
