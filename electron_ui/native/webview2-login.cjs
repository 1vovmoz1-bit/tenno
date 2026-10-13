'use strict';
/** Reuse TENNO TRADE's own legacy WebView2 profile without inspecting any browser files.
 * The native helper yields candidate WFM JWTs via a private inherited pipe;
 * only the Python engine verifies them with /v2/me. Nothing is sent to Svelte.
 */
const {spawn}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');

function nativeHostPath({packaged=false,resourcesPath='',root=path.resolve(__dirname,'..','..')}={}){
  return packaged?path.join(resourcesPath,'wfm_native','WFMLogin.exe'):
    path.join(root,'native_webview2','build','WFMLogin.exe');
}
function availableNativeHost(file,exists=fs.existsSync){return process.platform==='win32' && !!file && exists(file);}
function isCandidate(value){return typeof value==='string' && value.length>=8 && value.length<=8192 && !/\s/.test(value);}
/** Never include raw child output in errors; it may contain a bearer token. */
function runNativeHost({file,mode='probe',verify,spawnProcess=spawn,timeoutMs,signal}={}){
  if(!['probe','login','clear'].includes(mode))return Promise.reject(new Error('Недопустимый режим WebView2'));
  if(mode!=='clear' && typeof verify!=='function')return Promise.reject(new Error('Нет проверки WFM API'));
  if(!file)return Promise.reject(new Error('WebView2 не собран'));
  const duration=timeoutMs??(mode==='login'?220000:mode==='clear'?12000:16000);
  return new Promise(resolve=>{
    let child,done=false,pending=false,buffer='';
    const onAbort=()=>finish({kind:'cancelled'});
    const finish=(result)=>{
      if(done)return;
      done=true;clearTimeout(timer);
      signal?.removeEventListener?.('abort',onAbort);
      // Normal helper exit follows OK/CLOSE. Terminate stalled child only.
      if(child && child.exitCode===null){
        try{child.stdin.write('CLOSE\n');}catch{}
        setTimeout(()=>{if(child.exitCode===null){try{child.kill();}catch{}}},1000).unref?.();
      }
      resolve(result);
    };
    const timer=setTimeout(()=>finish({kind:'timeout'}),duration);
    if(signal?.aborted){finish({kind:'cancelled'});return;}
    signal?.addEventListener?.('abort',onAbort,{once:true});
    try{
      child=spawnProcess(file,mode==='login'?[]:['--'+mode],{
        stdio:['pipe','pipe','ignore'],windowsHide:mode!=='login',shell:false
      });
    }catch{finish({kind:'unavailable'});return;}
    function command(value){try{child.stdin.write(value+'\n');}catch{}}
    async function handleLine(line){
      if(done)return;
      if(line==='CLEARED' && mode==='clear'){finish({kind:'cleared'});return;}
      if(line==='NONE' && mode==='probe'){finish({kind:'missing'});return;}
      if(line==='CANCEL'){finish({kind:'cancelled'});return;}
      if(line.startsWith('ERROR\t')){finish({kind:'error',reason:'webview'});return;}
      if(!line.startsWith('JWT\t') || mode==='clear')return;
      const token=line.slice(4);
      if(!isCandidate(token)){command('RETRY');return;}
      if(pending)return;
      pending=true;
      try{
        const state=await verify(token);
        if(done)return;
        if(state?.connected){
          command('OK');
          finish({kind:'connected',state});
        }else{
          command('RETRY');
        }
      }catch{
        if(!done)command('RETRY');
      }finally{pending=false;}
    }
    child.stdout?.setEncoding?.('utf8');
    child.stdout?.on?.('data',chunk=>{
      if(done)return;
      buffer+=String(chunk);
      // Do not retain arbitrarily long output from a compromised helper.
      if(buffer.length>20000){buffer='';finish({kind:'error',reason:'protocol'});return;}
      let at;
      while((at=buffer.indexOf('\n'))>=0){
        const line=buffer.slice(0,at).replace(/\r$/,'');
        buffer=buffer.slice(at+1);
        void handleLine(line);
      }
    });
    child.on?.('error',()=>finish({kind:'unavailable'}));
    child.on?.('exit',()=>{
      if(done)return;
      if(pending){ // API verification may still be resolving.
        return;
      }
      finish({kind:mode==='clear'?'error':mode==='probe'?'missing':'cancelled'});
    });
  });
}
module.exports={nativeHostPath,availableNativeHost,isCandidate,runNativeHost};
