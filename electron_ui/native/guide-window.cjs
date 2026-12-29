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

function publicCatalog(data) {
  return {
    items:(data.items || []).map(row => Object.fromEntries(publicFields
      .filter(field => typeof row[field]==='string').map(field => [field, row[field]]))),
    failed:data.failed || [], stale:data.stale || []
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
  constructor({BrowserWindow, foreground, toDip, load, openLink, onError}) {
    Object.assign(this,{BrowserWindow, foreground, toDip, load, openLink, onError});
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
      const bounds=guideBounds(this.toDip(game));
      if (!bounds) return;
      const win=new this.BrowserWindow({...bounds, show:false, frame:false, alwaysOnTop:true,
        skipTaskbar:true, resizable:false, fullscreenable:false, backgroundColor:'#0e1b23',
        webPreferences:{sandbox:true, contextIsolation:true, nodeIntegration:false,
          preload:path.join(__dirname,'guide-preload.cjs')}});
      this.win=win;
      win.setAlwaysOnTop(true,'screen-saver');
      win.webContents.setWindowOpenHandler(({url})=>{
        if (this.owns(win.webContents) && allowedGuideLink(url)) void this.openLink(url).catch(this.onError);
        return {action:'deny'};
      });
      win.webContents.on('will-navigate', event => event.preventDefault());
      win.once('blur',()=>{ if (this.win===win) this.close(); });
      win.once('closed',()=>{ if (this.win===win) { this.win=null; this.generation++; } });
      await this.load(win);
      // A slow file load or Python request must never summon the guide over an Alt+Tab.
      if (generation!==this.generation) return;
      const current=await this.foreground();
      if (generation!==this.generation) return;
      const latest=current && guideBounds(this.toDip(current));
      if (!latest) { this.close(); return; }
      win.setBounds(latest);
      win.show();
      win.focus();
    } catch (error) {
      if (generation===this.generation) { this.close(); this.onError(error); }
    } finally {
      if (generation===this.generation) this.opening=false;
    }
  }
}

module.exports={GuideWindow,guideBounds,publicCatalog,allowedGuideLink};
