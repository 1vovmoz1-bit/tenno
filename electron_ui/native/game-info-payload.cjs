'use strict';
// Never expose raw renderer objects to the game overlay.
const str=(x,max=120)=>typeof x==='string'?x.trim().slice(0,max):'';
function gameInfoPayload(data){
  if(!data || typeof data!=='object')return null;
  if(data.kind==='selection'){
    if(!Array.isArray(data.rows)||!data.rows.length||data.rows.length>4)return null;
    const rows=data.rows.map(row=>({label:str(row?.label,80),value:str(row?.value,120)}));
    return rows.every(row=>row.label&&row.value)?{kind:'selection',rows}:null;
  }
  if(data.kind==='riven'){
    if(!Array.isArray(data.cards)||![1,2].includes(data.cards.length))return null;
    const cards=[];
    for(const card of data.cards){
      if(!Array.isArray(card?.attributes)||card.attributes.length<2||card.attributes.length>4)return null;
      const attributes=[];
      for(const a of card.attributes){
        const name=str(a?.name,80);
        if(!name||!Number.isFinite(a.value)||Math.abs(a.value)>=10000||
           !['%','м','с','x',''].includes(a.unit))return null;
        attributes.push({name,value:a.value,unit:a.unit});
      }
      cards.push({weapon:str(card.weapon,72),attributes,
        rank:Number.isInteger(card.rank)&&card.rank>=0&&card.rank<=8?card.rank:null,
        cycles:Number.isInteger(card.cycles)&&card.cycles>=0&&card.cycles<1000000?card.cycles:null});
    }
    return {kind:'riven',cards};
  }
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
