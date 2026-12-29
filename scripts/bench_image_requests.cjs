'use strict';
// Offline pressure test; use fresh Node processes for the two configurations.
const {spawnSync}=require('node:child_process');
const {MAX_IMAGE_INFLIGHT,makeImageRequestGate,transientImage}=require('../electron_ui/native/image-cache.cjs');
const MiB=2**20;
async function bench(bounded) {
  const size=2_400_000, count=24, gate=makeImageRequestGate();
  let active=0,peakActive=0,peakArrayBuffers=0;
  global.gc?.();
  const base=process.memoryUsage().arrayBuffers;
  const sample=()=>{peakArrayBuffers=Math.max(peakArrayBuffers,process.memoryUsage().arrayBuffers-base);};
  const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const caller=async i=>{
    active++;peakActive=Math.max(peakActive,active);
    try{
      const data=await transientImage('fixture'+i+'.png',{fetcher:async()=>{
        const body=new Uint8Array(size);
        await delay(50);sample();
        return new Response(body,{headers:{'content-type':'image/png'}});
      }});
      const response=new Response(data.bytes);
      const body=await response.arrayBuffer();
      if(body.byteLength!==size)throw Error('wrong fixture size');
      sample();
      await delay(8);
    }finally{active--;}
  };
  const timer=setInterval(sample,5),started=performance.now();
  try{await Promise.all(Array.from({length:count},(_,i)=>bounded?gate(()=>caller(i)):caller(i)));}
  finally{clearInterval(timer);}
  console.log(JSON.stringify({bounded,limit:bounded?MAX_IMAGE_INFLIGHT:count,count,
    compressedFixtureBytes:size,peakConcurrent:peakActive,peakOverlappingSourceMiB:+(size*peakActive/MiB).toFixed(2),
    peakArrayBuffersMiB:+(peakArrayBuffers/MiB).toFixed(2),elapsedMs:Math.round(performance.now()-started)}));
}
if(process.argv[2])bench(process.argv[2]==='bounded').catch(e=>{console.error(e);process.exitCode=1;});
else for(const mode of ['unbounded','bounded']){
  const p=spawnSync(process.execPath,['--expose-gc',__filename,mode],{stdio:'inherit'});
  if(p.status!==0)process.exit(p.status||1);
}
