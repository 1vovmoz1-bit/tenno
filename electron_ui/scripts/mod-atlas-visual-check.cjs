'use strict';
const {app,BrowserWindow}=require('electron');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const root=path.resolve(__dirname,'..');
const atlasUrl=pathToFileURL(path.join(root,'public','wukong','mod-frames','atlas')+path.sep).href;
const css=['src/theme.css','src/mod-card-themes.css','src/mod-frame-reforged.css']
  .map(name=>fs.readFileSync(path.join(root,name),'utf8')).join('\n')
  .replace(/url\('\/wukong\/mod-frames\/atlas\//g,"url('"+atlasUrl);
const art='<svg xmlns="http://www.w3.org/2000/svg" width="230" height="180"><defs><linearGradient id="a" x2="1" y2="1"><stop stop-color="#192d39"/><stop offset=".5" stop-color="#7a4a37"/><stop offset="1" stop-color="#1b3443"/></linearGradient></defs><rect width="230" height="180" fill="url(#a)"/><path d="M5 135 Q60 20 120 150 T225 40" stroke="#efca8a" stroke-width="8" fill="none" opacity=".75"/></svg>';
const image='data:image/svg+xml;base64,'+Buffer.from(art).toString('base64');
const names=['Автоматический Спуск','Авто Омни','Архонтовое Растяжение'];
const effects=['+10% к скорострельности','Наутилус имеет 17% шанс отремонтировать ближайшие повреждения фюзеляжа Рейлджека и тушит пожары. Восстановление: 20 с.','+4.1% к зоне поражения. Способности восстанавливают энергию после урона электричеством.'];
const themes=['common','uncommon','rare'];
const card=i=>'<div class="tenno-mod-card" data-mod-theme="'+themes[i]+'" data-mod-rank-stage="'+(i?'max':'base')+'">'+
 '<div class="tenno-mod-rank"><span class="tenno-mod-polarity">Y</span><span class="tenno-mod-rank-value">РАНГ '+(i?i*5:0)+'</span><span class="tenno-mod-drain">'+(2+i*5)+'</span></div>'+
 '<div class="tenno-mod-image"><img src="'+image+'"></div>'+
 '<div class="tenno-mod-name">'+names[i]+'</div>'+
 '<div class="tenno-mod-stats">'+effects[i]+'</div>'+
 '<div class="tenno-mod-type">МОДИФИКАЦИЯ</div>'+
 '<div class="tenno-mod-fusion" data-verified="true">'+Array.from({length:i===2?10:5},(_,j)=>'<span class="'+(j<(i?i*5:0)?'filled':'')+'">◆</span>').join('')+'</div></div>';
const html='<!doctype html><meta charset="utf-8"><style>'+css+
'html,body{margin:0;background:#0b1620;color:#f7e6c9;font-family:Segoe UI,sans-serif}'+
'body{padding:15px}.tenno-item-dialog{position:relative!important;width:max-content!important;max-width:none!important;max-height:none!important;overflow:visible!important;display:flex!important;align-items:start!important;flex-direction:row!important;justify-content:flex-start!important;gap:21px!important;padding:18px!important;animation:none!important;transform:none!important}'+
'.tenno-item-dialog .tenno-mod-stats{overflow:hidden!important}.tenno-item-dialog .tenno-mod-image img{object-fit:cover}</style>'+
'<div class="tenno-item-dialog">'+themes.map((_,i)=>card(i)).join('')+'</div>';
async function capture(win,compact){
 win.setContentSize(1000,compact?580:780);
 await win.webContents.executeJavaScript('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
 const found=await win.webContents.executeJavaScript(`(()=>{
  const bound=e=>{const b=e.getBoundingClientRect();return {x:b.x,y:b.y,w:b.width,h:b.height,bottom:b.bottom}};
  return [...document.querySelectorAll('.tenno-mod-card')].map(c=>({
   card:bound(c),rank:bound(c.querySelector('.tenno-mod-rank')),
   art:bound(c.querySelector('.tenno-mod-image')),
   type:bound(c.querySelector('.tenno-mod-type')),
   pips:c.querySelectorAll('.tenno-mod-fusion span').length,
   overlay:getComputedStyle(c,'::after').backgroundImage,
   overlayPointer:getComputedStyle(c,'::after').pointerEvents
  }));
 })()`);
 assert.equal(found.length,3);
 for(let i=0;i<3;i++){
  const v=found[i];
  assert.ok(Math.abs(v.card.w-232)<1,'Card width changed '+JSON.stringify(v));
  assert.ok(Math.abs(v.card.h-(compact?390:418))<1,'Card height changed '+JSON.stringify(v));
  assert.ok(v.rank.x>=v.card.x && v.rank.x+v.rank.w<=v.card.x+v.card.w,'Rank outside shell');
  assert.ok(v.art.x>=v.card.x && v.art.x+v.art.w<=v.card.x+v.card.w,'Art outside shell');
  assert.match(v.overlay,/mod-frames/);assert.equal(v.overlayPointer,'none');
  assert.equal(v.pips,i===2?10:5);
 }
 const output=path.join(root,'mod-atlas-render-'+(compact?'compact':'normal')+'.png');
 fs.writeFileSync(output,(await win.capturePage()).toPNG());
 console.log('MOD ATLAS WINDOWS RENDER '+(compact?'COMPACT':'NORMAL')+' PASS '+JSON.stringify(found.map(v=>({h:v.card.h,artY:Math.round(v.art.y-v.card.y),plaqueY:Math.round(v.type.y-v.card.y),pips:v.pips}))));
}
app.whenReady().then(async()=>{
 const testDir=fs.mkdtempSync(path.join(os.tmpdir(),'tenno-frame-atlas-'));
 const testFile=path.join(testDir,'index.html');
 fs.writeFileSync(testFile,html);
 const win=new BrowserWindow({show:false,width:1000,height:780,webPreferences:{sandbox:false}});
 try{await win.loadFile(testFile);await win.webContents.executeJavaScript('document.fonts.ready');await capture(win,false);await capture(win,true);}
 finally{win.destroy();app.exit(0);}
}).catch(err=>{console.error(err);app.exit(1)});