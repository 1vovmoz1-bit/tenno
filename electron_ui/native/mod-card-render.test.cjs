'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const http=require('node:http');
const os=require('node:os');
const path=require('node:path');
const {promisify}=require('node:util');
const {spawn}=require('node:child_process');
const execFile=promisify(require('node:child_process').execFile);

// TENNO_CHROMIUM may point to a local Chrome, Chromium or Edge. Exercise the
// production Svelte bundle through its normal inventory and double-click flow.
async function installFixture(){
  let emit,items=[],writes=0;
  const calls=[];
  const later=(ms=30)=>new Promise(resolve=>setTimeout(resolve,ms));
  const invalidate=()=>emit({event:'public_cache',value:{inventory:{invalidated:true,state:{inventory_count:items.length}}}});
  window.tenno=new Proxy({
    onBackend(listener){emit=listener;return ()=>{}},
    call:async(cmd,args={})=>{
      calls.push({cmd,args});
      if(cmd==='publish'){writes++;throw new Error('test must never send an order');}
      if(cmd==='status')return {ok:true,data:{connected:true,verified:true}};
      if(cmd==='detail'){
        const data=items.find(i=>i.key===args.key);
        if(data?.key==='page-100')await later(130); // late A after B has been selected
        return {ok:!!data,data};
      }
      if(cmd==='inventory'){
        const matches=items.filter(i=>(args.category==='all'||args.category===i.category)&&
          (!args.keyword||(i.name||i.display_name).includes(args.keyword)));
        if(args.sort==='sell')matches.sort((a,b)=>b.sell-a.sell);
        const page=Math.min(args.page,Math.max(0,Math.ceil(matches.length/100)-1));
        const rows=args.summary_only?[]:matches.slice(page*100,(page+1)*100).map(i=>{
          const {stats,description,publish_eligible,...row}=i;return row;
        });
        return {ok:true,data:{items:rows,page,total:matches.length,priced:matches.length,state:{inventory_count:items.length}}};
      }
      return {ok:true,data:{}};
    }
  },{get(target,key){return target[key] || (key.startsWith('on')?()=>()=>{}:async()=>({ok:true}))}});
  const results=[];
  const shells=new Map();
  try {
    while(!emit || !document.querySelector('nav button')) await later();
    const hero=document.querySelector('.wukong-hero');
    const compact=hero.getBoundingClientRect().height===148 && getComputedStyle(document.querySelector('.command-stats')).marginBottom==='10px';
    [...document.querySelectorAll('nav button')].find(x=>x.textContent.includes('Инвентарь')).click();
    await later();
    // Real Svelte events with lightweight tiles, on-demand selected detail,
    // a selection outside the next page, and one-key (not full-row) quotes.
    items=Array.from({length:205},(_,i)=>({key:'page-'+i,name:'Строка '+String(i).padStart(3,'0'),
      category:'mods',quantity:4,sell:i+1,slug:'test_'+i,market_id:'id_'+i,tradable:true,
      publish_eligible:true,description:'Описание '+i,ru_description_ready:true,price_checked:10}));
    invalidate();await later();
    const tiles=()=>[...document.querySelectorAll('.ux-item-tile')];
    const pageButton=()=>document.querySelector('.ux-inventory-pagination button:last-child');
    if(tiles().length!==100||!pageButton())throw new Error('Missing first bounded page');
    pageButton().click();await later();tiles()[0].click();tiles()[1].click();await later(150);
    const title=()=>document.querySelector('.ux-inventory-selected-title').textContent;
    if(!title().includes('101'))throw new Error('Late selected detail replaced the newer key');
    const edit=(node,value)=>{node.value=value;node.dispatchEvent(new Event('input',{bubbles:true}));};
    const price=()=>document.querySelector('#inventory-sale-platinum');
    const quantity=()=>document.querySelector('#inventory-sale-quantity');
    edit(price(),'71');edit(quantity(),'2');
    emit({event:'price',value:{key:'page-101',sell:88,buy:77,price_checked:20}});
    pageButton().click();await later();
    if(tiles().length!==5||!title().includes('101')||price().value!=='71'||quantity().value!=='2')
      throw new Error('Page switch/quote discarded selection or edited sale data');
    const publish=document.querySelector('.ux-inventory-sale-actions button');
    if(!publish||publish.disabled)throw new Error('Verified selected detail not publish-ready');
    publish.click();await later();
    if(!publish.textContent.includes('Подтвердить')||writes)throw new Error('Publication confirmation guard changed');
    const search=document.querySelector('[aria-label="Поиск по инвентарю"]');
    edit(search,'020');await later(140);
    if(tiles().length!==1||!tiles()[0].textContent.includes('020'))throw new Error('Search outside current page failed');
    edit(search,'');await later(140);
    const sort=document.querySelector('.ux-list-tools select');sort.value='sell';sort.dispatchEvent(new Event('change',{bubbles:true}));await later();
    if(!tiles()[0].textContent.includes('204'))throw new Error('Global sort did not affect page 1');
    items=items.filter(item=>item.key!=='page-101');invalidate();await later();
    if(price())throw new Error('Removed item remained publishable');
    sort.value='name';sort.dispatchEvent(new Event('change',{bubbles:true}));await later();
    if(calls.some(({cmd,args})=>cmd==='inventory'&&args.page_size!==100))throw new Error('Unbounded inventory request');
    for(const [rarity,limit] of [['common',3],['uncommon',5],['rare',10],['common',0]]){
      const ranks=limit?[0,Math.floor(limit/2),limit]:[0];
      for(const rank of ranks){
        const name='Усиленная автоматическая перезарядка обоймы';
        const stats=Array.from({length:limit+1},(_,i)=>[`|DT_FIRE_COLOR| +${10*(1+i)}% к скорострельности`,'Восстанавливает энергию при попадании в голову.']);
        const item={key:'fixture',display_name:name,category:'mods',quantity:1,rarity,rank,fusion_limit:limit,stats,ru_description_ready:true};
        items=[item];invalidate();
        await later();
        const tile=document.querySelector('.ux-item-tile');
        tile.focus();tile.click();await later();
        const sidebarEffect=document.querySelector('.ux-inventory-mod-effect');
        const sidebarClean=sidebarEffect?.textContent.includes(`+${10*(1+rank)}%`) && !sidebarEffect.textContent.includes('DT_') && !sidebarEffect.title.includes('DT_');
        let explicitAccess=true;
        if(results.length===0){
          const button=document.querySelector('.ux-inventory-open-card');
          if(!button)throw new Error('Missing keyboard-accessible open-card button');
          button.focus();button.click();await later();
          const dialog=document.querySelector('dialog.tenno-item-dialog-backdrop');
          explicitAccess=dialog?.matches(':modal') && dialog.contains(document.activeElement);
          dialog.querySelector('.tenno-item-dialog').click();
          explicitAccess=explicitAccess && dialog.open;
          dialog.dispatchEvent(new Event('cancel',{cancelable:true}));await later();
          explicitAccess=explicitAccess && !document.querySelector('dialog.tenno-item-dialog-backdrop') && document.activeElement===button;
          tile.focus();
        }
        tile.dispatchEvent(new MouseEvent('dblclick',{bubbles:true}));
        await later();
        const dialog=document.querySelector('dialog.tenno-item-dialog-backdrop');
        const modal=dialog?.matches(':modal') && dialog.contains(document.activeElement);
        const card=document.querySelector('.tenno-mod-card');
        await Promise.all(card.closest('.tenno-item-dialog').getAnimations().map(anim=>anim.finished));
        const rect=card.getBoundingClientRect();
        const desc=card.querySelector('.tenno-mod-stats');
        const action=card.parentElement.querySelector('.ux-full');
        const frame=getComputedStyle(card,'::before').backgroundImage;
        if(!shells.has(frame)){
          const image=new Image();image.src=frame.match(/^url\(["']?([^)"']+)/)[1];await image.decode();
          const canvas=document.createElement('canvas');canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
          const ctx=canvas.getContext('2d');ctx.drawImage(image,0,0);
          const alpha=(x,y)=>ctx.getImageData(x,y,1,1).data[3];
          shells.set(frame,alpha(0,0)===0 && alpha(116,155)===0 && alpha(116,288)===0 && alpha(116,5)>200);
        }
        results.push({
          rarity,limit,rank,compact,explicitAccess,modal,sidebarClean,theme:card.dataset.modTheme,stage:card.dataset.modRankStage,
          pips:card.querySelectorAll('.tenno-mod-fusion span').length,
          filled:card.querySelectorAll('.tenno-mod-fusion .filled').length,
          width:rect.width,height:rect.height,effect:desc.textContent,
          fits:card.scrollHeight<=card.clientHeight+1 && desc.scrollHeight<=desc.clientHeight+1,
          actions:action.getBoundingClientRect().bottom<=innerHeight,
          frame,transparentShell:shells.get(frame),
          flat:getComputedStyle(card.querySelector('.tenno-mod-image')).clipPath==='none',
          rarityAttr:card.dataset.modRarity,family:card.dataset.modFamily
        });
        if(results.length===2)dialog.click();else action.click();
        await later();
        results.at(-1).focusReturned=document.activeElement===tile && !document.querySelector('dialog.tenno-item-dialog-backdrop');
      }
    }
    // Unsupported special families retain their existing treatment. Ensure
    // reference art is not used as a "universal" Riven/Requiem decoration.
    for(const [family,type,rank,limit] of [['riven','Riven Mod',2,8],['requiem','Requiem Mod',1,3]]){
      const name='Проверка '+family;
      items=[{key:'legacy-'+family,display_name:name,category:'mods',type,
        rarity:'Rare',quantity:1,rank,fusion_limit:limit,description:'Особый эффект'}];
      invalidate();await later();
      const tile=document.querySelector('.ux-item-tile');
      tile.focus();tile.click();await later();
      tile.dispatchEvent(new MouseEvent('dblclick',{bubbles:true}));await later();
      const card=document.querySelector('.tenno-mod-card');
      const dialog=card.closest('dialog');
      const action=card.parentElement.querySelector('.ux-full');
      results.push({legacy:true,family,layout:card.dataset.modFrame,theme:card.dataset.modTheme,
        noCrest:!card.querySelector('.tenno-mod-crest'),pips:card.querySelectorAll('.tenno-mod-fusion span').length,
        filled:card.querySelectorAll('.tenno-mod-fusion .filled').length,
        effects:card.querySelector('.tenno-mod-stats').textContent,
        modal:dialog?.matches(':modal'),actions:action.getBoundingClientRect().bottom<=innerHeight});
      action.click();await later();
      results.at(-1).focusReturned=document.activeElement===tile&&!document.querySelector('dialog.tenno-item-dialog-backdrop');
    }
  } catch(error){results.push({error:String(error)})}
  await fetch('/result',{method:'POST',body:JSON.stringify(results)});
}

test('inventory dialog renders real ranks, fits the screen and keeps all actions accessible',{
  skip:!process.env.TENNO_CHROMIUM && 'Set TENNO_CHROMIUM to a Chromium browser executable'
},async t=>{
  const ui=path.resolve(__dirname,'..');
  const temp=await fs.mkdtemp(path.join(os.tmpdir(),'tenno-frame-'));
  t.after(()=>fs.rm(temp,{force:true,recursive:true}));
  const dist=path.join(temp,'dist');
  await execFile(process.execPath,[path.join(ui,'node_modules/vite/bin/vite.js'),'build','--outDir',dist],{cwd:ui});
  const html=(await fs.readFile(path.join(dist,'index.html'),'utf8')).replace('<head>','<head><script src="/fixture.js"></script>');
  let acceptResult;
  const server=http.createServer(async(req,res)=>{
    const pathname=new URL(req.url,'http://localhost').pathname;
    if(pathname==='/result' && req.method==='POST'){
      const chunks=[];for await(const chunk of req) chunks.push(chunk);
      res.end();acceptResult(JSON.parse(Buffer.concat(chunks).toString()));return
    }
    if(pathname==='/'){res.setHeader('content-type','text/html');res.end(html);return}
    if(pathname==='/fixture.js'){res.setHeader('content-type','application/javascript');res.end(`(${installFixture})()`);return}
    try {
      const ext=path.extname(pathname);
      res.setHeader('content-type',({'.js':'application/javascript','.css':'text/css','.svg':'image/svg+xml'})[ext]||'application/octet-stream');
      res.end(await fs.readFile(path.join(dist,pathname)));
    } catch {res.statusCode=404;res.end()}
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  t.after(()=>server.close());
  for(const height of [680,600]){
    const child=spawn(process.env.TENNO_CHROMIUM,[
      '--headless','--no-sandbox','--disable-dev-shm-usage','--disable-gpu','--disable-background-networking',
      '--no-first-run',`--user-data-dir=${path.join(temp,'profile-'+height)}`,
      `--window-size=1080,${height}`,`http://127.0.0.1:${server.address().port}/`
    ],{stdio:'ignore'});
    let timer;
    const exited=new Promise(resolve=>child.once('close',resolve));
    let rows;
    try {
      rows=await new Promise((resolve,reject)=>{
        acceptResult=resolve;
        timer=setTimeout(()=>reject(new Error('Inventory scenario timed out in renderer')),20000);
        child.once('error',reject);exited.then(()=>reject(new Error('Browser exited before the inventory scenario finished')));
      });
    } finally {clearTimeout(timer);child.kill();await exited}
    assert.equal(rows.length,12,JSON.stringify(rows.at(-1)));
    for(const row of rows.slice(0,10)){
      const {rarity,rank,limit}=row;
      assert.ok(row.compact && row.explicitAccess && row.modal && row.focusReturned && row.sidebarClean,JSON.stringify(row));
      assert.equal(row.theme,rarity);assert.equal(row.pips,limit);assert.equal(row.filled,rank);
      assert.equal(row.stage,rank===0?'base':rank===limit?'max':'ranked');
      assert.ok(row.fits && row.actions && row.flat && row.transparentShell,JSON.stringify(row));
      assert.equal(row.rarityAttr,rarity);assert.equal(row.family,'plain');
      assert.ok(row.effect.includes(`+${10*(1+rank)}%`) && !row.effect.includes('DT_'));
      const expected=height===680?418:390;
      assert.ok(row.frame.includes(`/mod-frames/reference/rim-${rarity}-${expected}-top5.svg`));
      assert.equal(row.height,expected);assert.equal(row.width,232);
    }
    for(const row of rows.slice(10)){
      assert.equal(row.layout,'legacy');
      assert.equal(row.theme,row.family);
      assert.ok(row.legacy && row.noCrest && row.modal && row.actions && row.focusReturned,JSON.stringify(row));
      assert.equal(row.pips,row.family==='riven'?8:3);
      assert.equal(row.filled,row.family==='riven'?2:1);
      assert.ok(row.effects.includes('Особый эффект'));
    }
  }
});
