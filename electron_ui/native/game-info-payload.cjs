'use strict';
// Never expose raw renderer objects to the game overlay.
const str=(x,max=120)=>typeof x==='string'?x.trim().slice(0,max):'';
function gameInfoPayload(data){
  if(!data || typeof data!=='object')return null;
  if(data.kind==='resource'){
    if(!['Fish','Ores','Gems'].includes(data.category))return null;
    const name_en=str(data.name_en);
    const name=str(data.name)||name_en;
    if(!name)return null;
    return {kind:'resource',category:data.category,name,...(name_en&&name_en!==name?{name_en}:{}),
      zone:str(data.zone),habitat:str(data.habitat),phase:str(data.phase),
      bait:str(data.bait),equipment:str(data.equipment),rarity:str(data.rarity)};
  }
  return null;
}
module.exports={gameInfoPayload};
