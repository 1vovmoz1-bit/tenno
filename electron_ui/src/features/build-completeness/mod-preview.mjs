// One timer for the entire editor. Never change selection while inspecting a mod.
export function previewController(onChange, delay=setTimeout, cancel=clearTimeout) {
  let active=null,timer=null,shown=false;
  function clear(owner) {
    if(owner && active!==owner)return;
    if(timer!==null)cancel(timer);
    timer=null; active=null;
    if(shown){shown=false;onChange(null);}
  }
  function begin(node,read,keyboard=false) {
    clear();
    active=node;
    const show=()=>{
      if(active!==node)return;
      timer=null;
      if(!node.isConnected){clear(node);return;}
      const data=read();
      if(!data){clear(node);return;}
      shown=true;onChange({node,...data});
    };
    if(keyboard)show();else timer=delay(show,1000);
  }
  return {begin,clear};
}

// Svelte action: update may run on rank changes without recreating the button.
export function previewTarget(controller) {
  return (node,initial)=>{
    let spec=initial;
    const start=()=>{if(spec?.key)controller.begin(node,spec.read);};
    const stop=()=>controller.clear(node);
    const focus=()=>{if(spec?.key && node.matches(':focus-visible'))controller.begin(node,spec.read,true);};
    const pointer=e=>{if(e.pointerType!=='touch')start();};
    const events={pointerenter:pointer,pointerleave:stop,pointerdown:stop,focus,blur:stop,dragstart:stop,pointercancel:stop};
    for(const [name,fn] of Object.entries(events))node.addEventListener(name,fn);
    return {
      update(next){if(spec?.key!==next?.key)stop();spec=next;},
      destroy(){stop();for(const [name,fn] of Object.entries(events))node.removeEventListener(name,fn);}
    };
  };
}

export function popupPosition(anchor,width,height,vw,vh) {
  const edge=7, gap=9;
  const left=anchor.left-width-gap>=edge ? anchor.left-width-gap :
    anchor.right+gap+width<=vw-edge ? anchor.right+gap : (vw-width)/2;
  const top=anchor.top+(anchor.height-height)/2;
  return {left:Math.max(edge,Math.min(vw-width-edge,left)),top:Math.max(edge,Math.min(vh-height-edge,top))};
}

// Paint the already resolved source artwork. Even tenno-image's no-store
// responses must never be fetched a second time just to inspect a card.
// A late source load updates the preview; an error keeps its neutral glyph.
export function previewArtwork(canvas,image){
  canvas.hidden=true;
  const draw=()=>{
    if(!image?.naturalWidth || !image.naturalHeight){canvas.hidden=true;return;}
    const size=Math.max(image.naturalWidth,image.naturalHeight),scale=Math.min(1,768/size);
    canvas.width=Math.max(1,Math.round(image.naturalWidth*scale));
    canvas.height=Math.max(1,Math.round(image.naturalHeight*scale));
    try{
      const ctx=canvas.getContext('2d');
      if(!ctx){canvas.hidden=true;return;}
      ctx.drawImage(image,0,0,canvas.width,canvas.height);
      canvas.hidden=false;
    }catch{canvas.hidden=true;}
  };
  const error=()=>{canvas.hidden=true;};
  image?.addEventListener('load',draw);
  image?.addEventListener('error',error);
  draw();
  return {destroy(){
    image?.removeEventListener('load',draw);
    image?.removeEventListener('error',error);
    canvas.hidden=true;
    canvas.width=canvas.height=1;
  }};
}
