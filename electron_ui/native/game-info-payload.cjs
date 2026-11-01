'use strict';
// Never expose raw renderer objects to the game overlay.
const str=(x,max=120)=>typeof x==='string'?x.trim().slice(0,max):'';
function gameInfoPayload(data){
  if(!data || typeof data!=='object')return null;
  if(data.kind==='resource'){
    if(!['Fish','Ores','Gems'].includes(data.category))return null;
    const name=str(data.name);
    if(!name)return null;
    return {kind:'resource',category:data.category,name,
      zone:str(data.zone),habitat:str(data.habitat),phase:str(data.phase),
      bait:str(data.bait),equipment:str(data.equipment),rarity:str(data.rarity)};
  }
  return null;
}
module.exports={gameInfoPayload};
