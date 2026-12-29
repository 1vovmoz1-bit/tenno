'use strict';
// The game reports physical client pixels. Convert the client rectangle once
// on its own monitor, then place every reward relative to that same origin.
function relicLayout(geometry, toDip) {
  const box=geometry?.client;
  const slots=geometry?.slots;
  if (!box || ![box.x,box.y,box.width,box.height].every(Number.isFinite) ||
      box.width<1 || box.height<1 || !Array.isArray(slots) || !slots.length || slots.length>4) return null;
  const area=toDip(box);
  const sx=area.width/box.width, sy=area.height/box.height;
  if (!(sx>0 && sy>0)) return null;
  const anchors=[];
  for(const entry of slots) {
    if (!Number.isInteger(entry.slot) || entry.slot<0 || entry.slot>3 ||
        !Number.isFinite(entry.x) || !Number.isFinite(entry.y) ||
        entry.x<=0 || entry.x>=box.width || entry.y<0 || entry.y>=box.height ||
        anchors.some(a=>a.slot===entry.slot)) return null;
    anchors.push({slot:entry.slot,center:entry.x*sx});
  }
  anchors.sort((a,b)=>a.center-b.center);
  let pitch=Math.min(area.height*.3,360);
  for(let i=1;i<anchors.length;i++) pitch=Math.min(pitch,anchors[i].center-anchors[i-1].center);
  pitch=Math.min(pitch,2*anchors[0].center,2*(area.width-anchors.at(-1).center));
  if (pitch<60) return null;
  const left=Math.round(anchors[0].center-pitch/2);
  const width=Math.round(anchors.at(-1).center+pitch/2)-left;
  const height=Math.min(226,Math.round(area.height*.205));
  const top=Math.max(0,Math.min(area.height-height, Math.round(Math.max(...slots.map(s=>s.y))*sy)));
  return {bounds:{x:area.x+left,y:area.y+top,width,height},
    cards:anchors.map(a=>({slot:a.slot,left:Math.round(a.center-left-pitch/2)+4,width:Math.floor(pitch)-8}))};
}

// A result can only complete its own pending opening. Ended sessions stay ended,
// even if an old OCR callback, price or watchdog fires after the next reward.
function relicSession(){
  let current=null;
  return {
    accept(value){
      if (!value?.opening_id) return false;
      if (value.pending) current=value.opening_id;
      return current===value.opening_id;
    },
    matches(id){return current!==null && current===id;},
    close(){current=null;}
  };
}
module.exports={relicLayout,relicSession};
