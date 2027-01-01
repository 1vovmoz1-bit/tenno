'use strict';
// GET /builds/:slug is the public read-only route at www.arsenyx.com/docs/api.
async function publicBuild(slug, request=fetch){
  if(typeof slug!=='string'||!/^[-_a-zA-Z0-9]{1,100}$/.test(slug))throw Error('Проверь код билда Arsenyx.');
  const response=await request('https://api.arsenyx.com/builds/'+slug,{
    redirect:'error',credentials:'omit',signal:AbortSignal.timeout(12000),
    headers:{Accept:'application/json'}
  });
  if(!response.ok)throw Error('Arsenyx · HTTP '+response.status);
  const chunks=[];
  let size=0;
  for await(const chunk of response.body){
    if((size+=chunk.length)>512*1024)throw Error('Ответ Arsenyx больше 512 КБ.');
    chunks.push(chunk);
  }
  const reply=JSON.parse(Buffer.concat(chunks).toString('utf8'));
  if(reply.slug!==slug || !['PUBLIC','UNLISTED'].includes(reply.visibility))
    throw Error('Нет подтверждения доступности билда Arsenyx.');
  const {name,item,formaCount,buildData}=reply;
  return {name,item,formaCount,buildData};
}
module.exports={publicBuild};
