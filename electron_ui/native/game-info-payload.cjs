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
  if(data.kind==='order'){
    const name=str(data.name),type=data.type;
    const price=Number(data.price),quantity=Number(data.quantity);
    if(!name||!['buy','sell'].includes(type)||
      !Number.isInteger(price)||price<1||price>900000||
      !Number.isInteger(quantity)||quantity<1||quantity>9999)return null;
    return {kind:'order',name,type,price,quantity,visible:data.visible!==false};
  }
  return null;
}
module.exports={gameInfoPayload};
