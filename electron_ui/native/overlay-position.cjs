'use strict';
const fs=require('node:fs');
const path=require('node:path');

// BrowserWindow bounds and screen work areas are already in DIP, including on
// mixed-scale desktops. Store offsets from the work area, never physical pixels.
function fit(bounds,area){
  const width=Math.min(bounds.width,area.width),height=Math.min(bounds.height,area.height);
  const x=Math.max(area.x,Math.min(bounds.x,area.x+area.width-width));
  const y=Math.max(area.y,Math.min(bounds.y,area.y+area.height-height));
  return {x,y,width,height};
}

function createOverlayPosition({screen,dir,key}){
  const file=()=>path.join(dir(),key+'-position.json');
  let recenter;
  function reset(){
    fs.rmSync(file(),{force:true});
    recenter?.();
  }
  function place(win,initial,onError){
    let saved;
    try { saved=JSON.parse(fs.readFileSync(file(),'utf8')); }
    catch { /* Missing or damaged settings use the game center. */ }
    let dirty=false,pending;
    function restore(){
      clearImmediate(pending);
      const display=screen.getAllDisplays().find(d=>d.id===saved?.displayId);
      if(display && Number.isSafeInteger(saved.x) && Number.isSafeInteger(saved.y)){
        const area=display.workArea;
        win.setBounds(fit({...initial,x:area.x+saved.x,y:area.y+saved.y},area));
      }else{
        win.setBounds(fit(initial,screen.getDisplayMatching(initial).workArea));
      }
    }
    restore();
    recenter=()=>{ saved=null; dirty=false; restore(); };
    win.on('will-move',(event,proposed)=>{
      clearImmediate(pending);
      // Following the cursor allows crossing a seam even while the window
      // itself is clamped entirely to one monitor.
      const {id,workArea}=screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
      const bounds=fit({...initial,x:proposed.x,y:proposed.y},workArea);
      saved={displayId:id,x:bounds.x-workArea.x,y:bounds.y-workArea.y};
      dirty=true;
      if(Object.keys(bounds).some(k=>bounds[k]!==proposed[k])){
        event.preventDefault();
        // Apply after Windows has cancelled the out-of-bounds native move.
        pending=setImmediate(()=>{if(!win.isDestroyed())win.setBounds(bounds);});
      }
    });
    screen.on('display-metrics-changed',restore);
    screen.on('display-removed',restore);
    win.once('closed',()=>{
      clearImmediate(pending);
      recenter=null;
      screen.off('display-metrics-changed',restore);
      screen.off('display-removed',restore);
      if(!dirty)return;
      try{
        const target=file();
        fs.writeFileSync(target+'.tmp',JSON.stringify(saved));
        fs.renameSync(target+'.tmp',target);
      }catch(error){onError(error);}
    });
  }
  return {place,reset};
}

module.exports={createOverlayPosition};
