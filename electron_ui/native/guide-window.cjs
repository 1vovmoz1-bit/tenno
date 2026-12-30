'use strict';
const path = require('node:path');
const publicFields = ['category','name','name_ru','search_alias','ref','zone','habitat','phase','bait',
  'equipment','rarity','refinement','image','description','acquisition','wiki','guide_source','market'];

function guideBounds(game) {
  if (!game || !['x','y','width','height'].every(key => Number.isFinite(game[key])) ||
      game.width < 1 || game.height < 1) return null;
  const width = Math.min(780, game.width);
  const height = Math.min(475, game.height);
  return {x:Math.round(game.x + (game.width-width)/2), y:Math.round(game.y + (game.height-height)/2),
    width:Math.round(width), height:Math.round(height)};
}

const validRevision = value => typeof value === 'string' && /^[a-f0-9]{32}$/.test(value);
const fieldSet = new Set(publicFields);

function publicCatalog(data, knownRevision='') {
  const revision = validRevision(data.revision) ? data.revision : '';
  const status = {revision, failed:data.failed || [], stale:data.stale || []};
  if (data.unchanged === true && revision && revision === knownRevision) {
    return {...status, unchanged:true};
  }
  if (!Array.isArray(data.items)) throw new Error('Invalid guide catalog response');
  // Python already projects display fields. Keep this boundary defensive without
  // creating a second dictionary per row on the normal (all-safe) path.
  const items = data.items.map(row => Object.keys(row).every(key=>fieldSet.has(key) && typeof row[key]==='string')
    ? row : Object.fromEntries(publicFields.filter(key=>typeof row[key]==='string').map(key=>[key,row[key]])));
  return {...status, items};
}

async function readGuideRelic(engine,name) {
  if(typeof name!=='string' || !/^(?:(?:Lith|Meso|Neo|Axi) [A-Z][0-9]{1,4}|Requiem (?:I{1,3}|IV|Eterna))$/.test(name))
    throw new Error('Invalid relic');
  const {tables}=await engine.request('item_database',{guide_only:true,guide_relic:name},15000);
  if(!Array.isArray(tables))throw new Error('Invalid reward tables');
  return {tables};
}

function createGuideReader(engine) {
  let pending=null;
  return async (localOnly, candidate) => {
    const revision = validRevision(candidate) ? candidate : '';
    const read=()=>engine.request('item_database',
      {local_only:localOnly===true,guide_only:true,known_revision:revision},180000)
      .then(data=>publicCatalog(data,revision));
    if(localOnly===true)return read();
    // Closing and reopening the overlay can change the revision it actually owns.
    // Share an in-flight reply only with a caller holding that exact revision.
    while(pending) {
      if(pending.revision===revision)return pending.promise;
      try{await pending.promise;}catch{} // a new caller may still retry
    }
    const promise=read().finally(()=>{pending=null;});
    pending={revision,promise};
    return promise;
  };
}

function allowedGuideLink(input) {
  try {
    const url = new URL(input);
    return url.protocol === 'https:' && !url.username && !url.password && !url.port &&
      ((url.hostname === 'wiki.warframe.com' && url.pathname.startsWith('/w/')) ||
      (url.hostname === 'warframe.market' && /^\/items\/[a-z0-9_]+$/.test(url.pathname)));
  } catch { return false; }
}

class GuideWindow {
  constructor({BrowserWindow, foreground, toDip, load, openLink, onError, position, preload="guide-preload.cjs", boundsFor=guideBounds}) {
    Object.assign(this,{BrowserWindow, foreground, toDip, load, openLink, onError, position, preload, boundsFor});
    this.generation=0;
    this.win=null;
    this.opening=false;
  }
  owns(sender) { return !!this.win && !this.win.isDestroyed() && sender===this.win.webContents; }
  close() {
    this.generation++;
    const win=this.win;
    this.win=null;
    this.opening=false;
    if (win && !win.isDestroyed()) win.close();
  }
  async toggle() {
    if (this.opening || this.win) { this.close(); return; }
    this.opening=true;
    const generation=++this.generation;
    try {
      const game = await this.foreground();
      if (!game || generation!==this.generation) return;
      const bounds=this.boundsFor(this.toDip(game));
      if (!bounds) return;
      const win=new this.BrowserWindow({...bounds, show:false, frame:false, alwaysOnTop:true,
        skipTaskbar:true, movable:true, maximizable:false, resizable:false, fullscreenable:false, backgroundColor:'#0e1b23',
        webPreferences:{sandbox:true, contextIsolation:true, nodeIntegration:false,
          preload:path.join(__dirname,this.preload)}});
      this.win=win;
      win.setAlwaysOnTop(true,'screen-saver');
      win.webContents.setWindowOpenHandler(({url})=>{
        if (this.openLink && this.owns(win.webContents) && allowedGuideLink(url)) void this.openLink(url).catch(this.onError);
        return {action:'deny'};
      });
      win.webContents.on('will-navigate', event => event.preventDefault());
      win.on('blur',()=>{ if (this.win===win && this.modalPicker!==win) this.close(); });
      win.once('closed',()=>{ if (this.win===win) { this.win=null; this.generation++; } });
      await this.load(win);
      // A slow file load or Python request must never summon the guide over an Alt+Tab.
      if (generation!==this.generation) return;
      const current=await this.foreground();
      if (generation!==this.generation) return;
      const latest=current && this.boundsFor(this.toDip(current));
      if (!latest) { this.close(); return; }
      if (this.position) this.position.place(win,latest,this.onError);
      else win.setBounds(latest);
      win.show();
      win.focus();
    } catch (error) {
      if (generation===this.generation) { this.close(); this.onError(error); }
    } finally {
      if (generation===this.generation) this.opening=false;
    }
  }
}

module.exports={readGuideRelic,GuideWindow,guideBounds,publicCatalog,createGuideReader,allowedGuideLink};
