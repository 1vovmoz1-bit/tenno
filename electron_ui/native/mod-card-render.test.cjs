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
  let emit,items=Array.from({length:254},(_,i)=>({key:'cold-'+i,name:'Строка '+i})),writes=0;
  const calls=[];
  const later=(ms=30)=>new Promise(resolve=>setTimeout(resolve,ms));
  // The pager schedules a separate render. Wait for its result even on slow headless hosts.
  async function waitForPage(ready, label){
    const limit=performance.now()+4000;
    while(!ready()){
      if(performance.now()>=limit)throw new Error('Inventory did not finish rendering '+label);
      await later(16);
    }
  }
  const invalidate=()=>emit({event:'public_cache',value:{inventory:{invalidated:true,state:{inventory_count:items.length}}}});
  window.tenno=new Proxy({
    onBackend(listener){emit=listener;return ()=>{}},
    call:async(cmd,args={})=>{
      calls.push({cmd,args});
      if(cmd==='market_preview')return {ok:true,data:{ticket:'fixture',summary:'SELL 2 × 71'}};
      if(cmd==='market_confirm'||cmd==='publish'){writes++;throw new Error('test must never send an order');}
      if(cmd==='orders')return {ok:true,data:{orders:[]}};
      if(cmd==='status')return {ok:true,data:{connected:true,verified:true}};
      if(cmd==='item_database'){
        if(args.release)return {ok:true,data:{}};
        const rows=[
          {ref:'a',category:'Primary',name:'Corvas Prime',name_ru:'Корвас Прайм',masteryReq:14,prime:true,owned:true,mastered:true},
          ...Array.from({length:73},(_,i)=>({ref:'b'+i,category:'Primary',name:'Test '+i,
            name_ru:'Предмет '+i,masteryReq:0,mastered:false,owned:false}))
        ];
        if(args.detail_ref){
          const row=rows.find(x=>x.ref===args.detail_ref);
          if(row.ref==='b0')await later(130);
          return {ok:args.revision===1,data:{detail:{...row,criticalMultiplier:2.5999999,criticalChance:0.4,statusChance:0.125,
            description:'English effect',description_ru:'<DT_IMPACT_COLOR>Ударный урон'}}};
        }
        if(args.keyword==='Медленно')await later(350);
        const matches=rows.filter(row=>(args.category==='all'||args.category===row.category) &&
          (args.progress==='all'||row[args.progress]) && (row.name.includes(args.keyword)||row.name_ru.includes(args.keyword)));
        return {ok:true,data:{revision:1,progress_known:true,synced:'fixture',owned_count:1,mastered_count:1,count:rows.length,
          total:matches.length,page:args.page,items:matches.slice(args.page*72,(args.page+1)*72)}};
      }
      if(cmd==='detail'){
        const data=items.find(i=>i.key===args.key);
        if(data?.key==='page-100')await later(130); // late A after B has been selected
        return {ok:!!data,data};
      }
      if(cmd==='market_week')return {ok:true,data:{scanned:1,items:[
        {name:'Тест',median:1234.5,volume:10000,turnover:12345000}
      ]}};
      if(cmd==='inventory'){
        const matches=items.filter(i=>(args.category==='all'||args.category===i.category)&&
          (!args.keyword||(i.name||i.display_name).includes(args.keyword)));
        if(args.sort==='sell')matches.sort((a,b)=>b.sell-a.sell);
        const page=Math.min(args.page,Math.max(0,Math.ceil(matches.length/100)-1));
        const rows=args.summary_only?[]:matches.slice(page*100,(page+1)*100).map(i=>{
          const {stats,description,publish_eligible,...row}=i;return row;
        });
        const valuation={coverage:84.6,freshItems:200,staleItems:15,freshMinutes:30,newestPrice:1700000000,value:8835,top:[],totalItems:254,pricedItems:215,unpricedItems:39,byCategory:[
          {category:'relics',value:3834,items:47},{category:'prime',value:2544,items:85},
          {category:'mods',value:2457,items:83},{category:'other',value:0,items:0}
        ]};
        return {ok:true,data:{valuation:args.valuation_only?valuation:{value:1,top:[],byCategory:[]},items:rows,page,total:matches.length,priced:matches.length,state:{inventory_count:items.length}}};
      }
      return {ok:true,data:{}};
    }
  },{get(target,key){return target[key] || (key.startsWith('on')?()=>()=>{}:async()=>({ok:true}))}});
  const results=[];
  const shells=new Map();
  try {
    while(!emit || !document.querySelector('nav button')) await later();
    const titlebar=document.querySelector('.tt-titlebar');
    await waitForPage(()=>document.querySelector('.activity-list')?.textContent.includes('0 ордеров получено'),'order activity');
    if(titlebar.textContent.includes('ордеров получено') || getComputedStyle(titlebar,'::after').content!=='none')
      throw new Error('Order history or duplicate ornament leaked into title bar');
    const wordmark=document.querySelector('.brand-name img');
    await wordmark.decode();
    if(wordmark.width>document.querySelector('.sidebar').clientWidth || wordmark.alt!=='TENNO TRADE')
      throw new Error('Sidebar wordmark does not fit');
    const hero=document.querySelector('.wukong-hero');
    const heroRect=hero.getBoundingClientRect();
    const statsRect=hero.querySelector('.command-stats').getBoundingClientRect();
    const compact=heroRect.height>=141 && heroRect.height<=196 && statsRect.top>=heroRect.top && statsRect.bottom<=heroRect.bottom && hero.querySelectorAll('.command-stat').length===3;
    const navigate=label=>[...document.querySelectorAll('nav button')].find(x=>x.textContent.includes(label)).click();
    navigate('Аналитика');
    await waitForPage(()=>document.querySelector('.tt-astro-value b')?.textContent.replace(/\s/g,'')==='8835','cold valuation');
    if(calls.some(x=>x.cmd==='inventory'&&!x.args.valuation_only)||
        !document.querySelector('.tenno-inventory-valuation').textContent.includes('215 из 254'))
      throw new Error('Cold valuation depends on inventory pages or lacks coverage');
    navigate('Мои сделки');
    await waitForPage(()=>document.querySelector('.ux-market-empty button:not(:disabled)'),'market tab');
    document.querySelector('.ux-market-empty button').click();
    await waitForPage(()=>document.querySelectorAll('.ux-market-item .tt-journal-amount').length===2,'market amounts');
    const amounts=[...document.querySelectorAll('.ux-market-item .tt-journal-amount')];
    const right=amounts[0].getBoundingClientRect().right;
    for(const amount of amounts){
      const icon=amount.querySelector('img').getBoundingClientRect();
      const range=document.createRange();
      range.selectNodeContents(amount.lastChild);
      const number=range.getBoundingClientRect();
      if(range.getClientRects().length!==1 || icon.right>number.left || Math.abs(number.right-right)>1 ||
          Math.abs(icon.top+icon.height/2-number.top-number.height/2)>3)
        throw new Error('Market platinum alignment');
    }
    navigate('Оценка инвентаря');
    await waitForPage(()=>document.querySelector('.tt-astro-value b')?.textContent.replace(/\s/g,'')==='8835','return to valuation');
    navigate('Инвентарь');
    await later();
    // Real Svelte events with lightweight tiles, on-demand selected detail,
    // a selection outside the next page, and one-key (not full-row) quotes.
    items=Array.from({length:205},(_,i)=>({key:'page-'+i,name:'Строка '+String(i).padStart(3,'0'),
      category:'mods',quantity:4,sell:i+1,slug:'test_'+i,market_id:'id_'+i,tradable:true,
      publish_eligible:true,description:'Описание '+i,ru_description_ready:true,price_checked:10}));
    invalidate();
    const tiles=()=>[...document.querySelectorAll('.ux-item-tile')];
    const pageButton=()=>document.querySelector('.ux-inventory-pagination button:last-child');
    await waitForPage(()=>tiles().length===100 && pageButton() && !pageButton().disabled,'first page');
    if(tiles().length!==100||!pageButton())throw new Error('Missing first bounded page');
    const side=document.querySelector('.ux-inventory-context-compact');
    const list=document.querySelector('.tt-inventory .ux-list-panel');
    const ornament=getComputedStyle(side.querySelector('.ux-context-empty'),'::before');
    if(Math.abs(list.getBoundingClientRect().top-side.getBoundingClientRect().top)>1 ||
       ornament.content!=='none') // Approved frameless archive removes the mirrored corner.
      throw new Error('Inventory panel misaligned or obsolete corner visible');
    const active=document.querySelector('.sidebar nav button.active');
    const clasp=getComputedStyle(active,'::after');
    if(clasp.content!=='none' || getComputedStyle(active).boxShadow==='none')
      throw new Error('Navigation lost its active accent or displays the old clasp');
    pageButton().click();
    await waitForPage(()=>tiles().length===100 && tiles()[0].textContent.includes('100'),'second page');
    tiles()[0].click();tiles()[1].click();await later(150);
    const title=()=>document.querySelector('.ux-inventory-selected-title').textContent;
    if(!title().includes('101'))throw new Error('Late selected detail replaced the newer key');
    const edit=(node,value)=>{node.value=value;node.dispatchEvent(new Event('input',{bubbles:true}));};
    const price=()=>document.querySelector('#inventory-sale-platinum');
    const quantity=()=>document.querySelector('#inventory-sale-quantity');
    edit(price(),'71');edit(quantity(),'2');
    emit({event:'price',value:{key:'page-101',sell:88,buy:77,price_checked:20}});
    pageButton().click();
    await waitForPage(()=>tiles().length===5,'third page');
    if(tiles().length!==5||!title().includes('101')||price().value!=='71'||quantity().value!=='2')
      throw new Error('Page switch/quote discarded selection or edited sale data');
    const publish=document.querySelector('.ux-inventory-sale-actions button');
    if(!publish||publish.disabled)throw new Error('Verified selected detail not publish-ready');
    publish.click();await later();
    if(!publish.textContent.includes('Подтвердить')||writes)throw new Error('Publication confirmation guard changed');
    const search=document.querySelector('[aria-label="Поиск по инвентарю"]');
    edit(search,'020');await waitForPage(()=>tiles().length===1,'search result');
    if(tiles().length!==1||!tiles()[0].textContent.includes('020'))throw new Error('Search outside current page failed');
    edit(search,'');await waitForPage(()=>tiles().length===100,'cleared search');
    const sort=document.querySelector('.ux-list-tools select');sort.value='sell';sort.dispatchEvent(new Event('change',{bubbles:true}));await later();
    await waitForPage(()=>tiles()[0]?.textContent.includes('204'),'sorted page');
    if(!tiles()[0].textContent.includes('204'))throw new Error('Global sort did not affect page 1');
    items=items.filter(item=>item.key!=='page-101');invalidate();await later();
    await waitForPage(()=>!price(),'removed item');
    if(price())throw new Error('Removed item remained publishable');
    sort.value='name';sort.dispatchEvent(new Event('change',{bubbles:true}));await later();
    if(calls.some(({cmd,args})=>cmd==='inventory'&&!args.valuation_only&&args.page_size!==100))throw new Error('Unbounded inventory request');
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
        const title=card.querySelector('.tenno-mod-name');
        if(getComputedStyle(title).scrollbarWidth!=='none' || title.scrollWidth>title.clientWidth+1)
          throw new Error('Mod title clipped or native scrollbar visible: '+title.textContent);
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
    // A previous Primed trim inherited the legacy top:50% and painted over the type.
    items=[{key:'primed',name:'Болевая Точка Прайм',category:'mods',type:'Melee Mod',
      rarity:'Legendary',slug:'primed_pressure_point',market_id:'fixture-prime',quantity:3,
      rank:0,fusion_limit:10,stats:[['+15% урона в ближнем бою']],ru_description_ready:true}];
    invalidate();
    await waitForPage(()=>tiles()[0]?.textContent.includes('Болевая'),'Primed tile');
    tiles()[0].click();await later();
    document.querySelector('.ux-inventory-open-card').click();await later();
    const prime=document.querySelector('.tenno-mod-card[data-mod-family="primed"]');
    if(!prime)throw new Error('Primed reference frame missing');
    const plate=prime.querySelector('.tenno-mod-type');
    const crest=prime.querySelector('.tenno-mod-crest');
    const copy=prime.querySelector('.tenno-mod-stats');
    const p=plate.getBoundingClientRect();
    if(plate.textContent.trim()!=='БЛИЖНИЙ БОЙ' || getComputedStyle(plate,'::after').content!=='none' ||
       getComputedStyle(plate,'::before').content!=='none' || getComputedStyle(crest,'::after').content!=='none' ||
       p.top<copy.getBoundingClientRect().bottom-1 || p.bottom>prime.querySelector('.tenno-mod-fusion').getBoundingClientRect().top ||
       plate.scrollWidth>plate.clientWidth+1 || parseFloat(getComputedStyle(copy).fontSize)<14)
      throw new Error('Primed type must remain unobstructed between description and rank');
    prime.parentElement.querySelector('.ux-full').click();await later();
    // Actual reference duo skins at both sizes. All values come from the
    // selected detail; fixtures intentionally make rank unrelated to charges.
    const duoCases=[
      {family:'riven',kind:'unveiled',category:'mods',type:'Riven Mod',rank:2,fusion_limit:8,veiled:false},
      {family:'riven',kind:'veiled',category:'mods',type:'Riven Mod',rank:0,fusion_limit:8,veiled:true},
      {family:'riven',kind:'unknown',category:'mods',type:'Riven Mod'},
      ...[3,2,1,0,null].map((charges,i)=>({family:'requiem',kind:charges===null?'unknown':'known',
        category:'requiem',type:'Parazon Mod',rank:99,fusion_limit:3,charges,
        game_ref:'/Lotus/Upgrades/Mods/Immortal/Immortal'+(i===0?'Six':'One')+'Mod'}))
    ];
    let currentCategory='mods';
    for(const [i,fixture] of duoCases.entries()){
      const {family,kind,category}=fixture;
      if(category!==currentCategory){
        document.querySelector('.ux-category-tab[aria-label="Реквием"]').click();
        currentCategory=category;await later();
      }
      items=[{key:'duo-'+i,display_name:'Проверка '+family,rarity:'Rare',quantity:1,
        description:'Особый эффект\nСледующая строка',...fixture}];
      invalidate();await later();
      const tile=document.querySelector('.ux-item-tile');
      tile.focus();tile.click();await later();
      tile.dispatchEvent(new MouseEvent('dblclick',{bubbles:true}));await later();
      const card=document.querySelector('.tenno-mod-card');
      const dialog=card.closest('dialog');
      const action=card.parentElement.querySelector('.ux-full');
      await Promise.all(card.closest('.tenno-item-dialog').getAnimations().map(anim=>anim.finished));
      const rect=card.getBoundingClientRect();
      const frame=getComputedStyle(card,'::before').backgroundImage;
      const decoded=new Image();decoded.src=frame.match(/^url\(["']?([^)"']+)/)[1];await decoded.decode();
      results.push({duo:true,family,kind,layout:card.dataset.modFrame,theme:card.dataset.modTheme,
        rankStage:card.dataset.modRankStage,chargeState:card.dataset.chargeState,rivenState:card.dataset.rivenState,
        width:rect.width,height:rect.height,frame,frameWidth:decoded.naturalWidth,frameHeight:decoded.naturalHeight,
        pips:card.querySelectorAll('.tenno-mod-fusion span').length,
        filled:card.querySelectorAll('.tenno-mod-fusion .filled').length,
        chargePips:card.querySelectorAll('.tenno-duo-charges span').length,
        chargeFilled:card.querySelectorAll('.tenno-duo-charges .filled').length,
        chargeLabel:card.querySelector('.tenno-duo-charges')?.getAttribute('aria-label'),
        unknownChargeText:card.querySelector('.tenno-duo-charge-unknown')?.textContent,
        rune:card.querySelector('.tenno-duo-rune img')?.getAttribute('src'),
        question:!!card.querySelector('.tenno-duo-question'),label:card.querySelector('.tenno-mod-type').textContent,
        effects:card.querySelector('.tenno-mod-stats').textContent,
        modal:dialog?.matches(':modal'),actions:action.getBoundingClientRect().bottom<=innerHeight});
      action.click();await later();
      results.at(-1).focusReturned=document.activeElement===tile&&!document.querySelector('dialog.tenno-item-dialog-backdrop');
    }
    const catalog=()=>document.querySelector('.db-page');
    [...document.querySelectorAll('nav button')].find(x=>x.textContent.includes('Справочник')).click();
    await waitForPage(()=>catalog()?.querySelector('.db-tile'),'catalog');
    const grid=catalog().querySelector('.db-grid');
    const first=grid.querySelector('.db-tile');
    if(grid.querySelectorAll('.db-tile').length!==72 || calls.some(x=>x.cmd==='item_database' && x.args.detail_ref))
      throw new Error('Unbounded catalog page or eager details');
    grid.querySelectorAll('.db-tile')[1].click(); // Late previous selection must not win.
    first.click();await later();
    const details=()=>catalog().querySelector('.db-details');
    const workspace=document.querySelector('.workspace');
    if(!first.querySelector('.db-mastered') || !first.querySelector('.db-owned') ||
       grid.querySelectorAll('.db-badges').length!==1 || !first.textContent.includes('МР 14') ||
       !['×2,6','40%','12,5%'].every(t=>details().textContent.includes(t)) ||
       !details().textContent.includes('Ударный урон') || /DT_|Corvas Prime|English effect/.test(details().textContent))
      throw new Error('Bad catalog localization or progress badges');
    // Legacy offline cache: preserve its three values, mark missing damage,
    // don't promote old description above stats and don't overflow the pane.
    const metrics=details().querySelector('.combat');
    const collapsedCopy=details().querySelector('details.db-description');
    if(!metrics || !collapsedCopy || collapsedCopy.open || !(metrics.compareDocumentPosition(collapsedCopy)&Node.DOCUMENT_POSITION_FOLLOWING) ||
       metrics.querySelector('.damage-heading b')?.textContent!=='Нет данных' ||
       metrics.scrollWidth>metrics.clientWidth+1)
      throw new Error('Bad catalog stats hierarchy, offline fallback or responsive layout');
    if(workspace.scrollHeight>workspace.clientHeight+1 || grid.scrollWidth>grid.clientWidth+1 ||
       details().getBoundingClientRect().bottom>innerHeight || grid.scrollHeight<=grid.clientHeight)
      throw new Error('Catalog scroll regions exceed viewport');
    grid.querySelector('.db-more').click();await later();
    if(grid.querySelectorAll('.db-tile').length!==74)throw new Error('Catalog pagination failed');
    await later(140);
    if(!details().textContent.includes('Корвас Прайм'))throw new Error('Late catalog detail replaced selection');
    const searchCatalog=catalog().querySelector('.db-search');
    edit(searchCatalog,'Медленно');
    await waitForPage(()=>calls.some(x=>x.cmd==='item_database' && x.args.keyword==='Медленно'),'delayed catalog search');
    edit(searchCatalog,'Предмет 70');
    await waitForPage(()=>grid.querySelector('.db-tile')?.textContent.includes('Предмет 70'),'Russian catalog search');
    await later(250);
    if(grid.querySelectorAll('.db-tile').length!==1 || !details().querySelector('.db-empty'))
      throw new Error('Filtered catalog has stale details');
    edit(searchCatalog,'Corvas');
    await waitForPage(()=>grid.querySelector('.db-prime'),'English catalog search');
    edit(searchCatalog,'');
    const progress=catalog().querySelector('select[aria-label="Мастерство и наличие"]');
    progress.value='owned';progress.dispatchEvent(new Event('change',{bubbles:true}));
    await waitForPage(()=>calls.some(x=>x.cmd==='item_database' && x.args.progress==='owned') &&
      grid.querySelector('.db-prime') && !catalog().querySelector('.db-refresh').disabled,'catalog progress');
    if(grid.querySelectorAll('.db-tile').length!==1 ||
       !calls.some(x=>x.cmd==='item_database'&&x.args.progress==='owned'&&x.args.revision===1&&x.args.page===0))
      throw new Error('Catalog filter did not reuse the open generation');
    [...document.querySelectorAll('nav button')].find(x=>x.textContent.includes('Аналитика')).click();
    await waitForPage(()=>document.querySelector('.tt-astro-value b'),'valuation dial');
    const dial=document.querySelector('.tt-astro');
    const total=dial.querySelector('b');
    const before=total.getBoundingClientRect();
    const plates=dial.querySelectorAll('.tt-plate');
    if(plates.length!==3 || total.textContent.replace(/\s/g,'')!=='8835')
      throw new Error('Incorrect valuation total or empty plate');
    for(const [i,expected] of ['3834пл.·43,4%','2544пл.·28,8%','2457пл.·27,8%'].entries()){
      const point=new DOMPoint(0,-76).matrixTransform(new DOMMatrix().rotate([75,198,312][i]));
      if(!plates[i].querySelector('path').isPointInFill(point))throw new Error('Incorrect sector placement');
      plates[i].dispatchEvent(new PointerEvent('pointerenter'));
      await later();
      const detail=dial.querySelector('.tt-astro-detail');
      const after=total.getBoundingClientRect();
      if(detail?.textContent.replace(/\s/g,'')!==expected || after.y!==before.y || after.x!==before.x ||
        detail.getBoundingClientRect().top<after.bottom || !plates[i].classList.contains('lit') ||
        !document.querySelectorAll('.tt-legend li')[i].classList.contains('lit'))
        throw new Error('Incorrect valuation hover '+i);
      plates[i].dispatchEvent(new PointerEvent('pointerleave'));
      await later();
      if(document.querySelector('.tt-astro-detail,.tt-plate.lit,.tt-legend .lit'))throw new Error('Stale valuation hover');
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
  // A verified, freshly-built production dist can be supplied for focused QA;
  // standalone CI still builds the exact checkout by default.
  const dist=process.env.TENNO_TEST_DIST?path.resolve(process.env.TENNO_TEST_DIST):path.join(temp,'dist');
  if(!process.env.TENNO_TEST_DIST)await execFile(process.execPath,[path.join(ui,'node_modules/vite/bin/vite.js'),'build','--outDir',dist],{cwd:ui});
  const html=(await fs.readFile(path.join(dist,'index.html'),'utf8')).replace('<head>','<head><script src="/fixture.js"></script>');
  let acceptResult;
  const server=http.createServer(async(req,res)=>{
    const pathname=new URL(req.url,'http://localhost').pathname;
    if(pathname==='/result' && req.method==='POST'){
      const chunks=[];for await(const chunk of req) chunks.push(chunk);
      res.end();acceptResult(JSON.parse(Buffer.concat(chunks).toString()));return
    }
    // Headless Chrome subtracts OS decorations from --window-size on Windows.
    // Pin the renderer viewport so both CSS breakpoints are actually exercised.
    if(pathname==='/680' || pathname==='/600'){
      res.setHeader('content-type','text/html');
      res.end(`<!doctype html><body style="margin:0"><iframe src="/" width="1080" height="${pathname.slice(1)}" style="border:0"></iframe>`);
      return;
    }
    if(pathname==='/'){res.setHeader('content-type','text/html');res.end(html);return}
    if(pathname==='/fixture.js'){res.setHeader('content-type','application/javascript');res.end(`(${installFixture})()`);return}
    try {
      const ext=path.extname(pathname);
      res.setHeader('content-type',({'.js':'application/javascript','.css':'text/css','.svg':'image/svg+xml','.webp':'image/webp'})[ext]||'application/octet-stream');
      res.end(await fs.readFile(path.join(dist,pathname)));
    } catch {res.statusCode=404;res.end()}
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  t.after(()=>server.close());
  for(const height of [680,600]){
    const child=spawn(process.env.TENNO_CHROMIUM,[
      '--headless',...(process.platform==='win32'?[]:['--no-sandbox']),'--disable-dev-shm-usage','--disable-gpu','--disable-background-networking',
      '--no-first-run',`--user-data-dir=${path.join(temp,'profile-'+height)}`,
      '--window-size=1200,820',`http://127.0.0.1:${server.address().port}/${height}`
    ],{stdio:'ignore'});
    let timer;
    const exited=new Promise(resolve=>child.once('close',resolve));
    let rows;
    try {
      rows=await new Promise((resolve,reject)=>{
        acceptResult=resolve;
        timer=setTimeout(()=>reject(new Error('Inventory scenario timed out in renderer')),45000);
        child.once('error',reject);exited.then(()=>reject(new Error('Browser exited before the inventory scenario finished')));
      });
    } finally {clearTimeout(timer);child.kill();await exited}
    assert.equal(rows.length,18,JSON.stringify(rows.at(-1)));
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
    const expectedHeight=height===680?418:390;
    const cases=rows.slice(10);
    for(const [i,row] of cases.entries()){
      assert.equal(row.layout,'duo');assert.equal(row.theme,row.family);
      assert.ok(row.duo && row.modal && row.actions && row.focusReturned,JSON.stringify(row));
      assert.ok(row.effects.includes('Особый эффект'));
      assert.equal(row.width,232);assert.equal(row.height,expectedHeight);
      assert.equal(row.frameWidth,232);assert.equal(row.frameHeight,expectedHeight);
      assert.ok(row.frame.includes(`/duo/${row.family==='requiem'?'requiem-base':'riven-frame'}-${expectedHeight}.webp`));
      if(row.family==='riven'){
        assert.equal(row.rivenState,row.kind);
        assert.equal(row.question,row.kind==='veiled');
        assert.equal(row.label,row.kind==='veiled'?'СКРЫТО':row.kind==='unveiled'?'РАСКРЫТО':'МОД РАЗЛОМА');
        assert.equal(row.pips,row.kind==='unknown'?0:8);
        assert.equal(row.filled,row.kind==='unveiled'?2:0);
        assert.equal(row.chargePips,0);
      }else{
        const expectedCharges=[3,2,1,0,null][i-3];
        assert.equal(row.pips,0);assert.equal(row.rankStage,undefined);
        assert.equal(row.chargeState,expectedCharges===null?'unknown':'known');
        assert.equal(row.chargePips,expectedCharges===null?0:3);
        assert.equal(row.chargeFilled,expectedCharges??0);
        if(expectedCharges===null)assert.ok(row.unknownChargeText.includes('не определены'));
        else assert.ok(row.chargeLabel.includes(`${expectedCharges} из 3`));
        assert.equal(row.label,'ПАРАЗОН');assert.equal(row.question,false);
        // ImmortalOne uses its own Lohk artwork since the stage 13 archive update.
        assert.equal(row.rune,i===3?'./wukong/mod-frames/duo/fass-symbol.svg':'./relic-art/rune-lohk.svg');
      }
    }
  }
});
