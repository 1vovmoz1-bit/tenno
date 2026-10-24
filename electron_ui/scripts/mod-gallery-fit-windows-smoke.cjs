'use strict';
const {app,BrowserWindow}=require('electron');
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const css=['src/theme.css','src/inventory-story.css','src/mod-card-themes.css','src/mod-frame-reforged.css']
  .map(p=>fs.readFileSync(path.join(root,p),'utf8')).join('\n')
  .replaceAll("url('/wukong/mod-frames/", "url('file:///"+path.join(root,'public','wukong','mod-frames').replaceAll('\\','/').replace(/^\//,'')+'/');
const fitting=fs.readFileSync(path.join(root,'src/mod-description-fit.mjs'),'utf8').replace(/^export /gm,'');
const fixtureSvg='<svg xmlns="http://www.w3.org/2000/svg" width="230" height="418" viewBox="0 0 230 418"><rect width="230" height="418" fill="#1a3445"/><path d="M0 70 L230 130 L230 340 L0 280 Z" fill="#986c46"/><text x="115" y="24" font-family="Arial" font-size="18" text-anchor="middle" fill="red">CARD HEADER</text><text x="115" y="380" font-family="Arial" font-size="20" text-anchor="middle" fill="red">BAKED TITLE</text></svg>';
const art='data:image/svg+xml;base64,'+Buffer.from(fixtureSvg).toString('base64');
const samples=[
  '+10% к скорострельности',
  'Наутилус имеет 17% шанс отремонтировать ближайшие повреждения фюзеляжа Рейлджека и тушит пожары в Рейлджеке. Восстановление: 20 с.',
  '+4.1% к зоне поражения. Способности, которые наносят урон электричеством, восстанавливают +2 энергии в секунду в течение 5 с.'
];
const card=(i)=>'<div class="tenno-mod-card" data-mod-theme="rare" data-mod-rank-stage="base">'+
  '<div class="tenno-mod-rank"><span class="tenno-mod-polarity">Y</span><span class="tenno-mod-rank-value">РАНГ 0</span><span class="tenno-mod-drain">2</span></div>'+
  '<div class="tenno-mod-image"><img src="'+art+'"></div>'+
  '<div class="tenno-mod-name">'+(i===0?'Автоматический Спуск':i===1?'Авто Омни':'Архонтовое Растяжение')+'</div>'+
  '<div class="tenno-mod-stats" title="'+samples[i]+'"><div class="tenno-mod-stats-line">'+samples[i]+'</div></div>'+
  '<div class="tenno-mod-type">МОДИФИКАЦИЯ</div>'+
  '<div class="tenno-mod-fusion">'+Array.from({length:5},()=>'<span>◆</span>').join('')+'</div></div>';
const tiles=Array.from({length:4},(_,i)=>'<button class="ux-item-tile"><span class="ux-thumb ux-mod-thumb"><img src="'+art+'"></span><strong>Мод '+i+'</strong><span class="ux-tile-meta">В наличии: 1</span></button>').join('');
const html='<!doctype html><meta charset="utf-8"><style>'+css+
  '\nhtml,body{background:#101b24;margin:0;color:#e9d4bb} body{padding:10px}.tenno-item-dialog{width:max-content!important;max-width:none!important;max-height:none!important;padding:16px!important;gap:15px!important;justify-content:start!important;align-items:start!important;animation:none!important}.ux-workspace{margin-top:12px}.ux-card-grid{max-height:none!important;overflow:visible!important;grid-template-columns:repeat(4,175px)!important}.ux-inventory-only-cards{width:740px}.tenno-item-dialog .tenno-mod-card{flex:0 0 232px!important}.tenno-mod-image img{object-fit:cover}</style>'+
  '<div class="tenno-item-dialog">'+Array.from({length:3},(_,i)=>card(i)).join('')+'</div>'+
  '<div class="ux-workspace"><div class="ux-card-grid ux-inventory-only-cards">'+tiles+'</div></div>'+
  '<script>'+fitting+';window.__fitActions=[...document.querySelectorAll(".tenno-mod-stats")].map(n=>fitModDescription(n,"fixture"));</script>';
async function inspect(win){
 return win.webContents.executeJavaScript('(()=>({cards:[...document.querySelectorAll(".tenno-mod-card")].map(el=>{const stats=el.querySelector(".tenno-mod-stats");const r=el.getBoundingClientRect();return {height:r.height,width:r.width,statsH:stats.clientHeight,scrollH:stats.scrollHeight,scrollable:stats.dataset.fitScrollable,font:getComputedStyle(stats).fontSize,lines:getComputedStyle(stats).lineHeight};}),thumbs:[...document.querySelectorAll(".ux-mod-thumb img")].map(el=>{const img=el.getBoundingClientRect();const box=el.parentElement.getBoundingClientRect();return {imgW:img.width,imgH:img.height,boxW:box.width,boxH:box.height,fit:getComputedStyle(el).objectFit,pos:getComputedStyle(el).objectPosition};})}))()');
}
async function render(win,height,suffix){
 win.setContentSize(1100,height);
 await win.webContents.executeJavaScript('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(r))))');
 const result=await inspect(win);
 assert.equal(result.cards.length,3);
 assert.equal(result.thumbs.length,4);
 for(const [i,x] of result.cards.entries()){
   assert.equal(Math.round(x.width),232);
   assert.equal(Math.round(x.height),height<620?390:418);
   assert.equal(x.scrollable,'false','Russian effect still scrolls: '+JSON.stringify({i,...x}));
   assert.ok(x.scrollH<=x.statsH+1,'Effects clipped: '+JSON.stringify({i,...x}));
 }
 for(const x of result.thumbs){
   assert.equal(x.fit,'cover');
   assert.equal(x.pos,'50% 33%');
   assert.ok(x.imgW<=x.boxW && x.imgH<=x.boxH);
 }
 assert.ok(parseFloat(result.cards[1].font)<11.5,'Long Cyrillic text must be smaller than old cutoff');
 const file=path.join(root,'inventory-mod-fit-'+suffix+'.png');
 fs.writeFileSync(file,(await win.capturePage()).toPNG());
 console.log('WINDOWS CARD FIT '+suffix+' PASS '+JSON.stringify(result.cards));
 console.log('WINDOWS THUMB '+suffix+' PASS '+JSON.stringify(result.thumbs[0]));
}
(async()=>{await app.whenReady();const win=new BrowserWindow({show:false,width:1100,height:790,webPreferences:{sandbox:false}});try{
 const htmlpath=path.join(root,'test-inventory-mod-visual.html');fs.writeFileSync(htmlpath,html);
 await win.loadFile(htmlpath);
 await win.webContents.executeJavaScript('document.fonts.ready');
 await render(win,790,'normal');
 await render(win,580,'compact');
 }finally{win.destroy();}
 app.exit(0);
})().catch(err=>{console.error(err);app.exit(1);});