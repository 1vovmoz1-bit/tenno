'use strict';
// Run ONLY in a temporary Windows CI workflow with Electron's Chromium renderer.
const {app,BrowserWindow}=require('electron');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const root=path.resolve(__dirname,'..');
const styles=['src/theme.css','src/mod-card-themes.css','src/mod-frame-reforged.css'];
const localMetal=pathToFileURL(path.join(root,'public','wukong','mod-frames')+path.sep).href;
const css=styles.map(p=>fs.readFileSync(path.join(root,p),'utf8'))
 .join('\n').replaceAll("url('/wukong/mod-frames/","url('"+localMetal);
const card=(rarity,rank,n)=>`<div class="tenno-mod-card" data-mod-theme="${rarity}" data-mod-rank-stage="${rank?'max':'base'}">
  <div class="tenno-mod-rank"><span class="tenno-mod-polarity">Y</span><span class="tenno-mod-rank-value">РАНГ ${rank}</span><span class="tenno-mod-drain">${10+rank}</span></div>
  <div class="tenno-mod-image"><span class="fixture-art">${rarity}</span></div>
  <div class="tenno-mod-name">Автоматический Спуск</div>
  <div class="tenno-mod-stats">+10% к скорострельности</div>
  <div class="tenno-mod-type">МОДИФИКАЦИЯ</div>
  <div class="tenno-mod-fusion" data-verified="true">${Array.from({length:n},(_,i)=>`<span class="${i<rank?'filled':''}">◆</span>`).join('')}</div>
</div>`;
const html=`<!doctype html><meta charset="utf-8"><style>${css}
html,body{margin:0;background:#101b23;color:#f7e2bd;font-family:Segoe UI,sans-serif}
body{padding:24px}
.tenno-item-dialog:has(.tenno-mod-card){display:flex!important;align-items:flex-start!important;max-width:none!important;width:max-content!important;gap:20px!important;padding:10px!important;background:transparent!important;position:relative!important}
.fixture-art{font-size:24px;letter-spacing:1px;color:#e3bb77}
.tenno-mod-image{background:linear-gradient(135deg,#182838,#58616c,#191f28)!important}
</style><div class="tenno-item-dialog">
${card('common',0,5)}
${card('uncommon',5,5)}
${card('rare',10,10)}
</div>`;
function inspect(){
  const rect=(el)=>{const r=el.getBoundingClientRect();return {left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height};};
  return [...document.querySelectorAll('.tenno-mod-card')].map(el=>{
    const rank=el.querySelector('.tenno-mod-rank'),img=el.querySelector('.tenno-mod-image');
    return {rarity:el.dataset.modTheme,card:rect(el),rank:rect(rank),img:rect(img),
      clip:getComputedStyle(el).clipPath,svg:getComputedStyle(el,'::before').backgroundImage,
      pips:el.querySelectorAll('.tenno-mod-fusion span').length,
      filled:el.querySelectorAll('.tenno-mod-fusion span.filled').length};
  });
}
async function main(){
  const dir=path.join(os.tmpdir(),'tenno-mod-card-render');
  fs.mkdirSync(dir,{recursive:true}); const page=path.join(dir,'render.html');
  fs.writeFileSync(page,html,'utf8');
  const win=new BrowserWindow({show:false,width:1090,height:720,backgroundColor:'#101b23',webPreferences:{sandbox:false}});
  try{
    await win.loadFile(page);
    await win.webContents.executeJavaScript('document.fonts.ready');
    const results=await win.webContents.executeJavaScript('('+inspect.toString()+')()');
    for (const x of results){
      assert.ok(Math.abs(x.card.width-232)<1,'card width '+JSON.stringify(x));
      assert.ok(Math.abs(x.card.height-418)<1,'card height '+JSON.stringify(x));
      const left=x.rank.left-x.card.left, right=x.card.right-x.rank.right;
      assert.ok(left>=42 && right>=42,'rank cuts the inner arch: '+JSON.stringify({rarity:x.rarity,left,right}));
      assert.ok(Math.abs(left-right)<1,'rank not centered: '+JSON.stringify({left,right}));
      const artY=x.img.top-x.card.top;
      assert.ok(artY>=68 && artY<=79,'art displaced: '+JSON.stringify({rarity:x.rarity,artY}));
      assert.match(x.clip,/^polygon\(/);
      assert.match(x.svg,/mod-frames/);
    }
    assert.deepEqual(results.map(x=>x.pips),[5,5,10]);
    assert.deepEqual(results.map(x=>x.filled),[0,5,10]);
    const out=path.join(root,'frame-geometry-windows.png');
    fs.writeFileSync(out,(await win.capturePage()).toPNG());
    console.log('WINDOWS CARD GEOMETRY PASS: '+JSON.stringify(results.map(x=>({rarity:x.rarity,width:x.card.width,height:x.card.height,rankInset:Math.round(x.rank.left-x.card.left),artY:Math.round(x.img.top-x.card.top),pips:x.pips}))));
    console.log('SCREENSHOT '+out);
    win.setContentSize(1090,600);
    await win.webContents.executeJavaScript('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))');
    const compact=await win.webContents.executeJavaScript('('+inspect.toString()+')()');
    for(const x of compact){
      assert.ok(Math.abs(x.card.width-232)<1,'compact width '+JSON.stringify(x));
      assert.ok(Math.abs(x.card.height-390)<1,'compact height '+JSON.stringify(x));
      assert.ok(x.rank.left-x.card.left>=42,'compact rank outside left arch');
      assert.ok(x.card.right-x.rank.right>=42,'compact rank outside right arch');
      assert.ok(x.img.top-x.card.top>=58 && x.img.top-x.card.top<=70,'compact art moved');
      assert.match(x.clip,/^polygon\(/);
    }
    const compactOut=path.join(root,'frame-geometry-windows-compact.png');
    fs.writeFileSync(compactOut,(await win.capturePage()).toPNG());
    console.log('WINDOWS COMPACT GEOMETRY PASS: '+JSON.stringify(compact.map(x=>({rarity:x.rarity,width:x.card.width,height:x.card.height,rankInset:Math.round(x.rank.left-x.card.left),artY:Math.round(x.img.top-x.card.top)}))));
    console.log('SCREENSHOT '+compactOut);
  } finally {win.destroy();}
}
app.whenReady().then(()=>main().then(()=>app.exit(0)).catch(err=>{console.error(err);app.exit(1)}));
