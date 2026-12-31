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
