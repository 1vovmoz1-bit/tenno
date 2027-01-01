<script>
  import HotkeySettings from './HotkeySettings.svelte';
  import {fissureArt, runeArt} from './relic-art.mjs';
  import {annotateRewards} from './features/relic-planner-v2/advice.mjs';
  import {relicCardQuote} from './relic-card-quote.mjs';
  import {onMount,tick} from 'svelte';
  import {installWorkspaceWheel} from './workspace-wheel.mjs';
  import {publishBlockReason,publicationPayload,samePublication} from './inventory-publish-readiness.mjs';
  import {makeInventoryPager,withQuote} from './inventory-page.mjs';
  import {inventoryEmptyText,orderSummary} from './inventory-messages.mjs';
  import {inventoryValuation,overviewMetrics} from './inventory-analytics.mjs';
  import {inventoryStatus,homeQuoteLabel,homeOrdersText} from './home-status.mjs';
  import './home-status.css';
  import SalesPlanner from './SalesPlanner.svelte';
  import {variantText} from './market-terminal.mjs';
  import {tradeName, tradeMatches, publicationResult} from './trade-labels.mjs';
  import WfmQuickQuotes from './WfmQuickQuotes.svelte';
  import {inventoryTypeLabel, inventoryImageSource, inventoryImageError, inventoryImageLoaded} from './inventory-display.mjs';
  import {descriptionLines, fitModDescription} from './mod-description-fit.mjs';
  import {modCardTheme, modFramePresentation, modFrameTypeLabel, modRequiemCharges, sanitizeModCardLines, modFusionPips, modUnverifiedRankTicks, modPolarity, modCapacityDrain} from './mod-card-theme.mjs';
  import './mod-card-themes.css';
  import './mod-frame-reforged.css';
  import './mod-frame-duo.css';
  import ModDuoCard from './ModDuoCard.svelte';
  import {mainCycleNames, isFreshCycle, mergeWorldSnapshots, worldStatus, sortFissures, fissureAccent, fissureMode, cycleCountdown, nextCycleExpiry} from './worldstate-view.mjs';

  import {canOpen as canOpenGoal,sameStack} from './features/goals/handoff.mjs';
  import {sections, routes} from './navigation.mjs';
  let route=$state('overview');
  let navigationRevision=0;
  const current=$derived(routes.get(route));
  const page=$derived(current.scene);
  let buildFarmId=$state('');
  let goalLink=$state.raw(null);
  async function openGoalAction(h) {
    if(route!=='goals' || !canOpenGoal(h))return;
    const generation=await choosePage(h.route,h.route==='routes' ? h.id : '',h);
    if(generation!==navigationRevision || h.route!=='items' || !h.id || !isDesktop())return;
    const previous=selected?.key;
    try {
      const result=await window.tenno.call('detail',{key:h.id});
      if(generation!==navigationRevision || selected?.key!==previous)return;
      if(!result?.ok || !sameStack(h,result.data))throw new Error();
      await openItemCard(result.data);
    } catch { if(generation===navigationRevision)notice('Этот стек больше не подтверждён. Вернись в цели и пересчитай план.',true); }
  }
  function openBuildFarm(id) {
    void choosePage('routes',id);
  }
  function openCraftFarm(id, quantity, recipeId, mode) {
    if(route!=='collection')return;
    void choosePage('routes',id,{craft:{id:recipeId,mode},quantity});
  }
  function returnToCraft() {
    if(route==='routes' && goalLink?.craft)void choosePage('collection','',{route:'collection',...goalLink.craft});
  }
  function reservesChanged(){
    closePlanner();
    prepared=[];publishConfirmation=null;
    notice('Резервы для крафта сохранены');
  }
  let workspaceElement;
  let statusReadFailed=$state(false);
  let state=$state({connected:null,inventory_count:null,verified:false,cached_inventory:false,catalog_count:0,orders_count:0,username:'',auto:false});
  let health=$state({state:'Ожидание EE.log',exists:false,lines:0,wfm:0,incoming:0});
  let inventoryRows=$state.raw([]);
  let orders=$state([]),events=$state([]),inquiries=$state([]),history=$state([]);
  let inventoryPriceErrors=$state({});
  let modRussianReady=$state(null);
  let modDescriptionStatus=$state({});
  let selected=$state(null),selectedOrder=$state(null),keyword=$state(''),category=$state('mods'),orderFilter=$state('all');
  let busy=$state(''),busyCommand=$state(''),publishing=$state(false),info=$state(''),error=$state(''),feed=$state([]);
  let quantity=$state(1),platinum=$state(1),confirmed=$state('');
  let inactiveEditor={quantity:1,platinum:1};
  let publishConfirmation=$state.raw(null);
  let publicationToConfirm=$derived(publicationPayload(selected,platinum,quantity));
  let publicationConfirmed=$derived(samePublication(publishConfirmation,publicationToConfirm));
  let itemDialog=$state(null),itemDialogTrigger;
  let salePriceEdited=$state(false),inventoryMarket=$state(null),inventoryMarketLoading=$state(false),inventoryMarketError=$state('');
  let inventoryMarketGeneration=0,inventoryMarketTimer=null;
  let preparedWarning=$state(''), preparedId=$state('');
  let salesPlan=$state.raw(null);
  // A restored inventory is read-only. The Python engine rechecks freshness on confirmation.
  let stockToast=$state(false),stockToastTimer=null;
  function dismissStockToast(){
    stockToast=false;
    if(stockToastTimer!==null){clearTimeout(stockToastTimer);stockToastTimer=null;}
  }
  function remindStock(){
    dismissStockToast();
    stockToast=true;
    stockToastTimer=setTimeout(()=>{stockToast=false;stockToastTimer=null;},8000);
  }
  let inventoryPublishReason=$derived(publishBlockReason(
    selected,state,platinum,quantity,{busy,busyCommand,publishing}));
  let savedView=$derived(state.connected && state.cached_inventory && !!inventoryPublishReason);
  let inventoryPublishReady=$derived(
    !!selected && state.connected &&
    !!selected.slug && !!selected.market_id && !inventoryPublishReason
  );
  let report=$state(null), market=$state([]),scope=$state(''),period=$state('30d');
  let basisName=$state(''),basisValue=$state(''),world=$state({cycles:[],fissures:[]});
  let worldError=$state(''),worldRefreshing=$state(false);
  let farmWorld=$state.raw(null);
  let diagnosticsBusy=$state(false);
  let prepared=$state([]),skipped=$state([]),preparedKind=$state('');
  let relicMatches=$state([]),relicAuto=$state(false),relicAutoStage=$state('off'),savedRelicRoi=$state.raw(null),marketStatus=$state('unknown');
  let relicAutoError=$state(''),manualPending=$state(false),relicPending=$state(false),relicOpening=$state(null);
  let clockNow=$state(Math.floor(Date.now()/1000));
  let unsubs=[];
  let overviewOrdersLoaded=$state(false);
  let staleOrdersWarning=$state(''),homeOrdersFailed=$state(false);
  let confirmedOrder=$state.raw(null), orderDialog=$state(null);
  const tradeMode=$derived(route);
  import {restore as restoreRivens,persist as persistRivens,syncRivens} from './features/rivens-contracts/explorer.mjs';
  const restoredRivens=restoreRivens();
  let gameSettings=$state.raw(null), gameSaving=$state(false);
  async function configureGame(change={},file=false){
    if(gameSaving)return;
    gameSaving=true;
    try{
      const answer=file?await window.tenno.gameSource(!gameSettings.linked):await window.tenno.call('game_settings',change);
      if(answer?.ok)gameSettings=answer.data;
      else if(!answer?.cancelled)notice(answer?.error||'Не удалось прочитать игровые настройки',true);
    }catch{notice('Нет связи с игровым журналом',true);}
    finally{gameSaving=false;}
  }
  const rivenSession=$state(restoredRivens.session);
  let rivenSaveError=$state(restoredRivens.error);
  $effect(()=>{
    if(!restoredRivens.error)rivenSaveError=!persistRivens(rivenSession);
  });
  let closeSuggestion=$state(null),lastExchange=null;
  const ownVariant=o=>variantText({...o,amber_stars:o.amberStars,cyan_stars:o.cyanStars},
    o.subtype_label ? {[o.subtype]:o.subtype_label} : {});
  const lotLabel=o=>o?.perTrade>1?'Цена за '+o.perTrade+' шт., пл.':'Цена за шт., пл.';
  function applyMarketResult(result){
    prepared=[];closePlanner();
    if(Array.isArray(result.orders)){
      orders=result.orders;state={...state,...result.state};overviewOrdersLoaded=true;
      selectedOrder=orders.find(o=>o.id===selectedOrder?.id)||null;
      if(overviewOrderOpen&&!selectedOrder)closeOverviewOrder();
      if(selectedOrder && page!=='Инвентарь'){
        platinum=selectedOrder.platinum;
        quantity=selectedOrder.quantity;
      }
    }
    staleOrdersWarning=result.uncertain?result.message:result.refresh_warning||'';
    notice(result.message||'WFM подтвердил изменение',!!staleOrdersWarning);
  }
  let overviewOrderOpen=$state(false);
  let overviewOrderSaveReady=$derived(
    !!selectedOrder && Number.isInteger(Number(platinum)) && Number(platinum)>=1 && Number(platinum)<=900000 &&
    Number.isInteger(Number(quantity)) && Number(quantity)>=1 && Number(quantity)<=9999 &&
    Number(quantity)%(selectedOrder.perTrade||1)===0 &&
    (Number(platinum)!==Number(selectedOrder.platinum) || Number(quantity)!==Number(selectedOrder.quantity))
  );
  // Page-local presentation state.
  const INVENTORY_PAGE_SIZE=100;
  let inventorySort=$state('name'), inventoryPage=$state(0), inventoryGridElement=$state(), itemCardOpen=$state(false);
  let relicContents=$state(null), relicContentsError=$state(''), relicContentsLoading=$state(false);
  let orderMode=$state('table'), orderDetailMode=$state('sell'), orderSort=$state('name');
  let orderMarket=$state(null),orderMarketLoading=$state(false),orderMarketError=$state('');
  let orderMarketGeneration=0,urgentItemGeneration=0;

  let analyticsMode=$state('summary'), marketMode=$state('top'), costExpanded=$state(false);
  let ocrKey=$state('Ctrl+Shift+R');
  const shortcutRows=[
    {id:'overlay',title:'Циклы и разломы',hint:'Таймеры поверх активного окна Warframe.',save:value=>window.tenno.overlayHotkeySet(value)},
    {id:'guide',title:'Поиск по справочнику',hint:'Введи название предмета. Esc вернёт управление игре.',save:value=>window.tenno.guideHotkeySet(value)},
    {id:'desk',title:'Торговый стол',hint:'Обращения WFM в игре. Esc вернёт управление игре.',save:value=>window.tenno.deskHotkeySet(value)},
    {id:'ocr',title:'OCR наград',hint:'Сканирование наград реликвий в активном окне Warframe.',save:value=>window.tenno.ocrHotkeySet(value)}
  ];
  import InventoryLiquidity from './InventoryLiquidity.svelte';
  let demandRevision=$state(0);
  function openDemand(item){
    const target={route:'market',label:'Проверить спрос',id:item.id,name:item.name,
      rank:item.rank,charges:item.charges,side:'sell'};
    if(canOpenGoal(target))void choosePage('market','',target);
  }
  async function valuationItem(item){
    const generation=await choosePage('items');
    const before=selected;
    try{
      const result=await window.tenno.call('detail',{key:item.id});
      if(generation!==navigationRevision || selected!==before)return;
      if(!result?.ok || !sameStack(item,result.data))throw Error();
      category=item.category;keyword=item.name;inventoryPage=0;
      focusItem(result.data);
      await tick();
      if(generation===navigationRevision && selected?.key===item.id)
        document.getElementById('inventory-sale-platinum')?.focus();
    }catch{if(generation===navigationRevision)notice('Вариант изменился. Обнови оценку инвентаря.',true);}
  }
  let inventoryStats=$state.raw(inventoryValuation([]));
  const metrics=$derived(overviewMetrics(state,inventoryStats,overviewOrdersLoaded && !staleOrdersWarning ? orders : null));
  const knownOrders=$derived(metrics.active!==null);
  const wfmLoginLabel=$derived(state.connected?'Вход в WFM выполнен':state.connected===false?'WFM: без входа':statusReadFailed?'WFM: нет данных':'Проверяем вход…');
  let syncError=$state(''),failedImport=$state(false);
  const syncMinute=$derived(Math.floor(clockNow/60));
  const nextHomeStep=$derived(inventoryStatus(state,statusReadFailed,syncError,syncMinute));
  const activeOrders=$derived(knownOrders ? orders.filter(o=>o.visible!==false) : []);

  const isDesktop=()=>typeof window!=='undefined' && !!window.tenno;
  const fmt=v=>v===null||v===undefined||v===''?'—':String(v);
  const stamp=v=>v?new Date(v*1000).toLocaleTimeString('ru-RU'):'—';
  const money=v=>v===null||v===undefined?'—':`${v} пл.`;
  const platinumIcon='./wukong/ui/platinum.png';
  const ducatIcon='./wukong/ui/ducats.png';
  // Mirror the overlay's unique highest sell price, using fresh OCR quotes only.
  const bestReward=$derived.by(()=>{
    const prices=relicMatches.map(row=>{
      const sell=row?.market?.sell;
      return row?.slug && !row.problem && row.market?.status==='fresh' && Number.isFinite(sell) && sell>0 ? sell : null;
    });
    const high=Math.max(0,...prices);
    return high>0 && prices.indexOf(high)===prices.lastIndexOf(high) ? prices.indexOf(high) : -1;
  });
  const platinumText=v=>v===null||v===undefined||v===''?null:String(v);
  // A unique vector icon for each filter. Paths stay inside the 24x24 viewBox.
  const categories=[
    ['mods','Моды','M5 3.5h14a1 1 0 0 1 1 1v15a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z M8 7h8v8H8z M10 17.5h4'],
    ['all','Все','M4.5 4.5h10.5a2 2 0 0 1 2 2V8 M7 8h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z M9 12h7 M9 15.5h5'],
    ['requiem','Реквием','M12 2.5 20 12l-8 9.5L4 12z M9 12h6 M12 9v6'],
    ['prime','Чертежи/части','M6 3h12v15a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3 M9 8h6 M9 12h6 M9 16h3 M4 18a3 3 0 0 0 6 0H4'],
    ['arcanes','Арканы','M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18z M15.5 7.5c-3.1-1.8-7.3.1-7.5 3.7-.2 2.8 2 4.9 4.6 4.5 2.1-.3 3.2-2.1 2.4-3.7-.7-1.4-2.5-1.8-3.8-.8 M7 6.5l1 1 M17.5 16.8l-1 1'],
    ['relics','Реликвии','M12 2.5c-4.6 0-7.5 4.2-7.5 9.5s2.9 9.5 7.5 9.5 7.5-4.2 7.5-9.5S16.6 2.5 12 2.5z M12 5.5v13 M7.2 9c1.1 1.5 2.8 2.3 4.8 2.3s3.7-.8 4.8-2.3 M7.2 15c1.1-1.4 2.8-2.3 4.8-2.3s3.7.9 4.8 2.3'],
    ['misc','Прочее','M3 7l9-4 9 4v10l-9 4-9-4z M3 7l9 5 9-5 M12 12v9']
  ];
  const picture=key=>{
    if(typeof key!=='string'||!key||key.includes('..')||key.includes(':')||key.includes('\\'))return '';
    return 'tenno-image://asset/item?key='+encodeURIComponent(key);
  };
  // Only the inventory bypasses persistent artwork caches; other pages retain theirs.
  const inventoryPicture=key=>{const image=picture(key);return image?image+'&transient=1':'';};
  const readable=tradeName;
  const archonColors={azure:'лазурный',crimson:'багровый',amber:'янтарный',violet:'фиолетовый',topaz:'топазовый',emerald:'изумрудный'};
  const itemName=x=>{
    const original=String(readable(x)).replace(/^(?:<[^>]{1,90}>\s*)+/,'').trim();
    const shard=original.match(/^(Tauforged\s+)?(Azure|Crimson|Amber|Violet|Topaz|Emerald)\s+Archon\s+Shard$/i);
    if(!shard)return original;
    const russian=`${shard[1]?'Тау-кованный ':''}${archonColors[shard[2].toLowerCase()]} осколок архонта`;
    return `${original} (${russian})`;
  };
  const itemDescription=x=>{
    const description=String(x?.description||x?.short_description||'').replace(/<[^>]+>/g,' ').replace(/\s+/g,' ').trim();
    if(description)return description.length>96?description.slice(0,95).trimEnd()+'…':description;
    return inventoryTypeLabel(x);
  };
  const orderLabel=tradeName;
  const orderSide=o=>o?.type==='buy'?'Покупка':o?.type==='sell'?'Продажа':'Неизвестно';
  const isMod=x=>['mods','requiem'].includes(x?.category) || String(x?.type||'').toLowerCase().includes('mod');
  let modCardLines=$derived(descriptionLines(selected, modDescriptionStatus[selected?.key]||'', modRussianReady));
  let modCardDisplayLines=$derived(sanitizeModCardLines(modCardLines));
  let modCardVersion=$derived(`${selected?.key||''}:${modCardDisplayLines.join('\n')}`);
  let modCardFusion=$derived(modFusionPips(selected));
  let modCardRankFallback=$derived(modUnverifiedRankTicks(selected));
  // A missing WFCD fusion limit must never be treated as an invented max rank.
  let modCardRankStage=$derived(modCardFusion.length && modCardFusion.every(Boolean)
    ? 'max' : Number.isInteger(selected?.rank) && selected.rank>0 ? 'ranked' : 'base');
  let modFrame=$derived(modFramePresentation(selected));
  let modCardPolarity=$derived(modPolarity(selected));
  let modCardDrain=$derived(modCapacityDrain(selected));
  const wikiLink=x=>'https://wiki.warframe.com/w/Special:Search?search='+encodeURIComponent(x?.wiki_query||x?.name||'');
  // Link only a verified WFM slug, never synthesize an item path from a label.
  const wfmItemUrl=x=>{
    const slug=String(x?.market_link_slug || x?.market_slug || (x?.market_id?x?.slug:'') || '');
    return /^[a-zA-Z0-9_-]{1,128}$/.test(slug)
      ? 'https://warframe.market/items/'+encodeURIComponent(slug)
      : 'https://warframe.market/';
  };
  const hasExactWfmLink=x=>/^[a-zA-Z0-9_-]{1,128}$/.test(String(x?.market_link_slug||x?.market_slug||(x?.market_id?x?.slug:'')||''));
  const suggestedSalePrice=(item,market=null)=>{
    // A completed public WFM fetch is authoritative even when it reports
    // zero online sellers; never fall back to an offline/stale cached ask.
    const stamp=Number(item?.price_checked);
    const now=Date.now()/1000;
    const fresh=Number.isFinite(stamp)&&stamp>now-900&&stamp<=now+60;
    const quote=market!==null?market.best_sell:
      (fresh && item?.price_scope!=='visible'?item?.sell:null);
    return typeof quote==='number'&&Number.isFinite(quote)&&quote>0?Math.ceil(quote):'';
  };
  function syncSuggestedSalePrice(item){
    // Inventory and order editors share numeric inputs. A delayed inventory
    // response must never replace a price in the active order editor.
    if(page!=='Инвентарь' || salePriceEdited)return;
    const next=suggestedSalePrice(item,inventoryMarket);
    if(next!==platinum)publishConfirmation=null;
    platinum=next;
  }
  function loadInventoryPeers(item){
    const generation=++inventoryMarketGeneration;
    if(inventoryMarketTimer)clearTimeout(inventoryMarketTimer);
    inventoryMarket=null;inventoryMarketError='';
    if(!isDesktop() || !(item?.market_id || item?.market_link_slug)){
      inventoryMarketLoading=false;
      inventoryMarketError='У предмета нет точного соответствия WFM.';
      return;
    }
    inventoryMarketLoading=true;
    // Rapid inventory navigation should not fire one WFM request per click.
    inventoryMarketTimer=setTimeout(async()=>{
      inventoryMarketTimer=null;
      try{
        const reply=await window.tenno.call('inventory_market',{key:item.key});
        if(generation!==inventoryMarketGeneration||selected?.key!==item.key)return;
        if(!reply?.ok)throw new Error(reply?.error||'Не удалось загрузить ордера WFM');
        inventoryMarket=reply.data;
        syncSuggestedSalePrice(selected);
      }catch(err){
        if(generation===inventoryMarketGeneration)inventoryMarketError=String(err?.message||err).slice(0,160);
      }finally{
        if(generation===inventoryMarketGeneration)inventoryMarketLoading=false;
      }
    },300);
  }
  let inventoryMatchingCount=$state(0),inventoryPricedCount=$state(0),inventoryCurrentPage=$state(0);
  let inventoryTotalPages=$derived(Math.max(1,Math.ceil(inventoryMatchingCount/INVENTORY_PAGE_SIZE)));
  let inventoryPending=$state(false),inventoryRevision=$state(0);
  let inventoryPageError=$state('');
  let detailGeneration=0,pendingDetailKey=null;
  function applyInventoryState(value){
    // Inventory reads must not replace a more recent login or order event.
    if(!value)return;
    for(const key of ['inventory_count','inventory_source','inventory_saved_at','verified','cached_inventory','sell_block_reason','synced','catalog_count'])
      if(Object.hasOwn(value,key))state[key]=value[key];
  }
  let valuationRequest=0,valuationTimer,expiryTimer;
  async function refreshValuation(){
    clearTimeout(valuationTimer);
    valuationTimer=null;
    const id=++valuationRequest;
    try{
      const answer=await window.tenno.call('inventory',{valuation_only:true,summary_only:true});
      if(id!==valuationRequest)return;
      const payload=answer?.data;
      if(!answer?.ok||!payload?.valuation)throw new Error(answer?.error||'Оценка инвентаря недоступна');
      applyInventoryState(payload.state);
      inventoryStats=payload.valuation;
      clearTimeout(expiryTimer);
      if(inventoryStats.nextChange)
        expiryTimer=setTimeout(refreshValuation,Math.max(1000,inventoryStats.nextChange*1000-Date.now()+500));
    }catch(err){
      if(id===valuationRequest)notice(err.message,true);
    }
  }
  function queueValuation(){
    valuationTimer??=setTimeout(refreshValuation,400);
  }
  $effect(()=>{
    if(isDesktop() && ['overview','valuation','deals'].includes(route)){
      void inventoryRevision;
      void refreshValuation();
    }
  });
  const pager=makeInventoryPager({
    call:args=>window.tenno.call('inventory',{...args,page_only:true}),
    apply:(payload,{summary})=>{
      if(!payload)return;
      inventoryPending=false;
      applyInventoryState(payload.state);
      inventoryMatchingCount=payload.total??0;
      inventoryPricedCount=payload.priced??0;
      if(!summary){
        if(inventoryPageError && error===inventoryPageError)error='';
        inventoryPageError='';
        const previous=new Map(inventoryRows.map(row=>[row.key,row]));
        inventoryRows=(payload.items||[]).map(row=>withQuote(row,previous.get(row.key)));
        inventoryCurrentPage=payload.page||0;
      }
    },
    failed:failure=>{
      if(inventoryPending)inventoryPageError=failure.message;
      inventoryPending=false;
      notice(failure.message,true);
    }
  });
  $effect(()=>{
    if(!isDesktop())return;
    const visible=page==='Инвентарь';
    const query=visible?{category,keyword,sort:inventorySort,page:inventoryPage,
      page_size:INVENTORY_PAGE_SIZE,summary_only:false}:null;
    void inventoryRevision;
    inventoryRows=[];inventoryPending=visible;
    pager.setQuery(query);
  });
  function inventoryNavigate(direction){
    inventoryPage=Math.max(0,Math.min(inventoryTotalPages-1,inventoryCurrentPage+direction));
    if(inventoryGridElement)inventoryGridElement.scrollTop=0;
  }
  let recentConfirmedTrades=$derived(history.filter(e=>{
    if(e?.event!=='game_trade')return false;
    if(period==='all')return true;
    const stamp=Date.parse(String(e.when||'').replace(' ','T'));
    const days={'1d':1,'7d':7,'30d':30}[period]||30;
    return Number.isFinite(stamp)&&stamp<=Date.now()+300000&&stamp>=Date.now()-days*86400000;
  }).slice(0,4));
  let filteredOrders=$derived(orders.filter(x=>(orderFilter==='all'||(orderFilter==='hidden'?x.visible===false:x.type===orderFilter))&&
    tradeMatches(x,keyword)));
  let visibleOrders=$derived.by(()=>{
    const rows=[...filteredOrders];
    rows.sort((a,b)=>orderSort==='price_desc'?Number(b.platinum??0)-Number(a.platinum??0):
      orderSort==='price_asc'?Number(a.platinum??0)-Number(b.platinum??0):
      orderSort==='quantity'?Number(b.quantity??0)-Number(a.quantity??0):readable(a).localeCompare(readable(b),'ru'));
    return rows;
  });
  let totals=$derived({sell:orders.filter(x=>x.type==='sell' && x.visible!==false).length,buy:orders.filter(x=>x.type==='buy' && x.visible!==false).length,hidden:orders.filter(x=>x.visible===false).length});
  // Exactly four stable cards; no invented states if the world-state API is unavailable.
  const cycleLocations=mainCycleNames;
  let overviewCycles=$derived.by(()=>{
    const lookup=new Map((world?.cycles||[]).map(item=>[item?.key,item]));
    return cycleLocations.map(location=>{
      const cycle=lookup.get(location.key);
      // Never project an old deadline into the future without live evidence.
      const available=Boolean(cycle && cycle.state && cycle.state!=='Нет данных' &&
        Number.isFinite(Number(cycle.expiry)) && Number(cycle.expiry)>clockNow);
      return {...location,...cycle,name:location.name,available,icon:`./wukong/cycle-icons/${location.key}.png`};
    });
  });
  let extraWorldCycles=$derived((world.cycles||[]).filter(e=>!cycleLocations.some(x=>x.key===e.key)));
  let freshFissures=$derived(sortFissures((world.fissures||[]).filter(e=>Number.isFinite(Number(e.expiry)) && Number(e.expiry)>clockNow)));
  let hasCycleData=$derived(overviewCycles.some(c=>c.available));

  function cycleRemaining(expiry){
    return cycleCountdown(expiry,clockNow);
  }

  // Ask the server for the next phase at the first verified transition.
  // Keep the normal minute refresh for retries and new fissures.
  $effect(()=>{
    if(!isDesktop() || !(route==='overview'||current.world||state.baro_reminders))return;
    const now=Date.now()/1000;
    const expiry=nextCycleExpiry(world.cycles,now);
    if(expiry===null)return;
    const timer=setTimeout(()=>fetchWorld(true),Math.ceil((expiry-now)*1000));
    return ()=>clearTimeout(timer);
  });

  // Decorations only: the API remains the single source of cycle state and expiry.
  function cycleStateBadge(state){
    const label=String(state||'').trim();
    const phase=label.toLocaleLowerCase('ru');
    if(phase.includes('ноч'))return {label,icon:'☾',tone:'night'};
    if(phase.includes('ден')||phase.includes('день'))return {label,icon:'☼',tone:'day'};
    if(phase.includes('холод'))return {label,icon:'❄',tone:'cold'};
    if(phase.includes('тепл')||phase.includes('тёпл'))return {label,icon:'☼',tone:'warm'};
    if(phase.includes('фэсс')||phase.includes('fass'))return {label,icon:'◉',tone:'fass'};
    if(phase.includes('вом')||phase.includes('vome'))return {label,icon:'✦',tone:'vome'};
    return {label:label||'—',icon:'◌',tone:'unknown'};
  }

  function logActivity(message,isError=false){
    feed=[{when:new Date().toLocaleTimeString('ru-RU'),message:String(message||''),error:isError},...feed].slice(0,50);
  }
  function notice(message,isError=false){
    if(isError)error=String(message||'Ошибка'); else info=String(message||'');
    logActivity(message,isError);
  }
  async function request(command,args={},label='Загрузка'){
    if(!isDesktop()){notice('Запусти Electron, веб-превью не подключено к Python',true);return null;}
    if(busy||publishing){notice('Подожди окончания текущей операции');return null;}
    busy=label;busyCommand=command;error='';
    try{
      const result=await window.tenno.call(command,args);
      if(!result?.ok)throw new Error(result?.error||'Нет ответа Python');
      return result.data;
    }catch(e){notice(e.message,true);return null;}
    finally{busy='';busyCommand='';}
  }
  function patchInventoryQuote(patch){
    if(!patch?.key)return;
    if(inventoryRows.some(row=>row.key===patch.key))
      inventoryRows=inventoryRows.map(row=>withQuote(row,patch));
    if(selected?.key===patch.key){selected=withQuote(selected,patch);syncSuggestedSalePrice(selected);}
    pager.quotesChanged(patch);
  }
  function patchModText(row){
    if(!row?.key||!row.ru_description_ready)return;
    if(inventoryRows.some(item=>item.key===row.key))
      inventoryRows=inventoryRows.map(item=>item.key===row.key?{...item,ru_description_ready:true}:item);
    if(row.key===selected?.key)
      selected={...selected,description:row.description,stats:row.stats,ru_description_ready:true};
  }
  async function loadSelectedDetail(item){
    const id=++detailGeneration;
    pendingDetailKey=item.key;
    try{
      const reply=await window.tenno.call('detail',{key:item.key});
      if(id!==detailGeneration||selected?.key!==item.key)return;
      if(!reply?.ok||reply.data?.key!==item.key)throw new Error(reply?.error||'Предмет не найден');
      const localized=selected;
      selected=selected.price_checked!=null?withQuote(reply.data,selected):reply.data;
      if(!selected.ru_description_ready&&localized.description!==undefined)patchModText(localized);
      if(selected.ru_description_ready)modDescriptionStatus={...modDescriptionStatus,[item.key]:''};
    }catch(e){
      if(id!==detailGeneration||selected?.key!==item.key)return;
      selected=null;itemCardOpen=false;publishConfirmation=null;notice(e.message,true);
    }finally{if(id===detailGeneration)pendingDetailKey=null;}
  }
  function applyInventory(payload,changed=null){
    if(!payload)return;
    if(Array.isArray(payload.rivens)&&!payload.preview_ignored&&payload.state?.verified===true)
      syncRivens(rivenSession,payload.rivens);
    applyInventoryState(payload.state);
    preparedId='';prepared=[];preparedWarning='';publishConfirmation=null;
    inventoryPriceErrors={};modDescriptionStatus={};
    inventoryRevision++;
    if(selected){
      const changedItem=!changed||changed.includes(selected.key);
      // A different stack or a reservation may change the selected sale limit
      // even when its own item row is identical. Revalidate only this detail.
      selected={...selected,...(changedItem?{sell:null,buy:null,price_checked:null,description:undefined,stats:undefined,ru_description_ready:false}:{}),
        publish_eligible:false,publish_block_reason:'Проверяем предмет после обновления…'};
      void loadSelectedDetail(selected);
    }
  }
  function finishInventorySync(){
    syncError='';
    closePlanner();
    if(selected)void loadInventoryPeers(selected);
    // Refresh only our listings, once per confirmed read. Never fetch global books.
    if(state.verified && state.connected)void fetchOrders();
  }
  async function chooseInventoryFile(){
    if(busy||publishing)return;
    busy='Импорт инвентаря';busyCommand='import_inventory';
    try{
      const result=await window.tenno.chooseInventory();
      if(result?.cancelled)return;
      if(!result?.ok)throw new Error(result?.error||'Не удалось импортировать инвентарь');
      if(result.data?.preview_ignored)throw new Error('В файле неполный снимок. Сохранены предыдущие данные.');
      applyInventory(result.data);
    }catch(e){failedImport=true;syncError=e.message;notice(syncError,true);return;}
    finally{busy='';busyCommand='';}
    error='';
    finishInventorySync();
    notice(state.verified?'Инвентарь импортирован':'Неполный снимок. Моды Разлома не загружены.',!state.verified);
  }
  async function helperSync(){
    if(busy||publishing)return;
    const result=await request('sync_helper',{invalidate_only:true},'Синхронизация из игры — может занять до 2 минут');
    if(!result){failedImport=false;syncError=error||'Не удалось получить инвентарь.';return;}
    applyInventory(result);
    finishInventorySync();
    notice(`Инвентарь: ${state.inventory_count} предметов`);
  }
  function focusItem(item){
    if(!item)return;
    publishConfirmation=null;
    if(selected?.key!==item.key)selected=item;
    if(isDesktop()&&pendingDetailKey!==item.key&&selected.publish_eligible===undefined)
      void loadSelectedDetail(item);
    quantity=Math.max(1,Math.min(Number(item.quantity||1),1));
    salePriceEdited=false;platinum=suggestedSalePrice(item);confirmed='';
    void loadInventoryPeers(item);
    // Every click prioritizes this exact item; backend skips fresh cached prices.
    if(item.slug||item.market_link_slug)queueInventoryPrices(false,[item.key],true);
  }
  async function openItemCard(item){
    if(!item)return;
    if(!itemCardOpen)itemDialogTrigger=document.activeElement;
    focusItem(item);
    itemCardOpen=true;
    await tick();
    if(!itemCardOpen||selected?.key!==item.key||!itemDialog)return;
    if(!itemDialog.open)itemDialog.showModal();
    // A double click bypasses the normal inventory FIFO price queue.
    // It is a read-only fetch, so it never publishes a WFM order.
    const generation=++urgentItemGeneration;
    if(isDesktop() && item.category!=='relics'){
      inventoryPriceErrors={...inventoryPriceErrors,[item.key]:false};
      window.tenno.call('price_urgent',{key:item.key,quote_only:true}).then(reply=>{
        if(generation!==urgentItemGeneration)return;
        if(!reply?.ok || !reply.data){inventoryPriceErrors={...inventoryPriceErrors,[item.key]:reply?.error||'Нет ответа WFM'};return;}
        patchInventoryQuote(reply.data);
        inventoryPriceErrors={...inventoryPriceErrors,[reply.data.key]:false};
      }).catch(e=>{if(generation===urgentItemGeneration)inventoryPriceErrors={...inventoryPriceErrors,[item.key]:String(e?.message||'Не удалось получить цену WFM').slice(0,160)};});
    }
    if(isMod(item) && isDesktop() && !item.ru_description_ready){
      const key=item.key;
      modDescriptionStatus={...modDescriptionStatus,[key]:'Загружаю русское описание…'};
      window.tenno.call('mod_localization_item',{key}).then(reply=>{
        if(reply?.ok && reply.data?.item){
          patchModText(reply.data.item);
        }
        if(!reply?.ok || !reply.data?.ready){
          modDescriptionStatus={...modDescriptionStatus,[key]:reply?.data?.reason||reply?.error||'Описание недоступно в русской базе WFCD'};
        }else modDescriptionStatus={...modDescriptionStatus,[key]:''};
      }).catch(()=>{modDescriptionStatus={...modDescriptionStatus,[key]:'Не удалось получить русское описание. Проверь подключение к интернету.'};});
    }

    relicContents=null;relicContentsError='';relicContentsLoading=false;
    if(item.category!=='relics')return;
    if(!isDesktop()){relicContentsError='Данные реликвий доступны в приложении Electron';return;}
    relicContentsLoading=true;
    try{
      const reply=await window.tenno.call('relic_contents',{key:item.key});
      if(!itemCardOpen||selected?.key!==item.key)return;
      if(!reply?.ok)throw new Error(reply?.error||'Таблица наград недоступна');
      relicContents=reply.data;
    }catch(e){if(itemCardOpen&&selected?.key===item.key)relicContentsError=String(e.message||e);}
    finally{if(itemCardOpen&&selected?.key===item.key)relicContentsLoading=false;}
  }
  async function closeItemCard(){
    const trigger=itemDialogTrigger;
    itemDialogTrigger=null;
    itemDialog?.close();
    itemCardOpen=false;relicContents=null;relicContentsError='';relicContentsLoading=false;
    await tick();
    if(trigger?.isConnected)trigger.focus();
  }

  async function queueInventoryPrices(force=false, keys=null, priority=false){
    if(!isDesktop())return;
    const rows=keys ? keys.map(key=>selected?.key===key?selected:inventoryRows.find(x=>x.key===key)).filter(Boolean) : inventoryRows;
    const candidates=rows.filter(x=>(x.slug&&x.market_id)||x.market_link_slug).map(x=>x.key);
    if(!candidates.length)return;
    try{
      const reply=await window.tenno.call('prices_start',{keys:candidates.slice(0,250),force,priority});
      if(!reply?.ok && force)notice(reply?.error||'Не удалось начать обновление цен',true);
      else if(force)notice(`Обновление цен в фоне: ${reply?.data?.queued||0} предметов`);
    }catch(e){if(force)notice(e.message,true);}
  }
  async function prices(){inventoryPriceErrors={};await queueInventoryPrices(true);}
  // Queue only the currently shown cards,
  // coalesced after filter/sort changes. Backend deduplicates and rate-limits.
  $effect(()=>{
    if(page!=='Инвентарь' || !isDesktop())return;
    const keys=inventoryRows.map(row=>row.key+':'+(row.market_id||'')).join('|');
    if(!keys)return;
    const timer=setTimeout(()=>queueInventoryPrices(false),600);
    return ()=>clearTimeout(timer);
  });

  async function login(){if(busy)return;try{const x=await window.tenno.login();if(x?.opened)notice('Открой WFM и войди в аккаунт в отдельном окне');else if(x?.connected)notice('WFM подключён через сохранённую сессию');}catch(e){notice(e.message,true);}}
  async function logout(){
    if(busy||!isDesktop())return;
    busy='Завершаю сессию WFM';busyCommand='logout';
    try{
      const x=await window.tenno.logout();syncRivens(rivenSession,[]);clearStats();
      publishConfirmation=null;staleOrdersWarning='';closeSuggestion=null;lastExchange=null;inquiries=[];state=x;orders=[];overviewOrdersLoaded=false;selectedOrder=null;closeOverviewOrder();notice('WFM отключён; сохранённая авторизация очищена');
    }catch(e){notice(e.message,true);}finally{busy='';busyCommand='';}
  }
  async function fetchOrders(){
    info='';
    const x=await request('orders',{},'Загружаю объявления WFM');
    if(!Array.isArray(x?.orders)){
      homeOrdersFailed=Boolean(x)||Boolean(error);
      if(overviewOrdersLoaded)staleOrdersWarning='Не удалось обновить ордера. Показан предыдущий список.';
      return;
    }
    homeOrdersFailed=false;staleOrdersWarning='';
    orders=x.orders;
    overviewOrdersLoaded=true;
    state={...state,...x.state};
    selectedOrder=orders.find(o=>o.id===selectedOrder?.id)||null;
    if(overviewOrderOpen&&!selectedOrder)closeOverviewOrder();
    logActivity(orderSummary(orders.length));
  }
  function pickOrder(o){
    if(!o)return;
    selectedOrder=o;quantity=o.quantity||1;platinum=o.platinum||1;
    confirmed='';orderDetailMode='sell';orderMarket=null;orderMarketError='';
    const generation=++orderMarketGeneration;
    if(!isDesktop()){orderMarketLoading=false;return;}
    orderMarketLoading=true;
    window.tenno.call('order_market',{id:o.id}).then(reply=>{
      if(generation!==orderMarketGeneration || selectedOrder?.id!==o.id)return;
      if(!reply?.ok)throw new Error(reply?.error||'WFM не вернул предложения');
      orderMarket=reply.data;
    }).catch(err=>{if(generation===orderMarketGeneration)orderMarketError=String(err.message||err);})
      .finally(()=>{if(generation===orderMarketGeneration)orderMarketLoading=false;});
  }
  function showOverviewOrder(order){
    if(busy || !order)return;
    if(overviewOrderOpen && selectedOrder?.id===order.id)return;
    pickOrder(order);
    overviewOrderOpen=true;
  }
  function closeOverviewOrder(){overviewOrderOpen=false;confirmed='';}
  function clickOverviewOrder(order){if(overviewOrderOpen)showOverviewOrder(order);}

  function closePlanner(){
    salesPlan=null;
    confirmed='';
    preparedId='';
  }
  async function openPlanner(patch={}){
    if(busy||publishing)return false;
    confirmed='';publishConfirmation=null;prepared=[];preparedId='';preparedWarning='';
    const result=await request('plan',{kind:'top',...patch},'Проверяю остатки и ордера');
    if(!result){
      if(salesPlan)salesPlan={...salesPlan,can_publish:false,warning:error};
      return false;
    }
    while(result.rows.length<result.row_count){
      const next=await request('plan',{plan_id:result.plan_id,offset:result.rows.length},'Загружаю остатки');
      if(!next?.rows?.length){
        if(salesPlan)salesPlan={...salesPlan,can_publish:false,warning:error};
        return false;
      }
      result.rows.push(...next.rows);
    }
    if(page!=='Инвентарь')return false;
    salesPlan=result;
    preparedId=result.plan_id;
    return true;
  }
  async function plan(kind){
    if(busy||publishing)return;
    prepared=[];preparedId='';confirmed='';preparedWarning='';
    const x=await request('plan',{kind},'Подбираю объявления');
    if(x){
      prepared=x.drafts||[];skipped=x.skipped||[];preparedKind=kind;
      preparedWarning=x.warning||(!x.can_publish && prepared.length?'Пересчитай план перед публикацией.':'');
      preparedId=x.can_publish?x.plan_id:'';
      notice(preparedWarning||`Подготовлено ${prepared.length} · пропущено ${skipped.length}`);
    }
  }
  async function publishPlan(){
    if(!preparedId||busy||publishing||(salesPlan&&!salesPlan.can_publish))return;
    if(confirmed!=='batch'){
      confirmed='batch';
      if(!salesPlan)notice(`Подтверди отправку ордеров (${prepared.length}) повторным нажатием`);
      return;
    }
    confirmed='';
    const x=await request('publish_prepared',{confirm:true,plan_id:preparedId},'Публикую пакет на WFM');
    preparedId='';prepared=[];
    if(!x){
      if(salesPlan)salesPlan={...salesPlan,can_publish:false,warning:error||'Проверь ордера и пересчитай план'};
      return;
    }
    closePlanner();
    const message=x.results.map(r=>publicationResult(r)).join(' | ');
    await fetchOrders();
    notice(message,x.results.some(r=>r.status==='uncertain'||r.status==='failed'));
  }
  async function publish(){
    if(route!=='items'||!selected||publishing)return;
    const generation=navigationRevision;
    if(!inventoryPublishReady){publishConfirmation=null;notice(inventoryPublishReason||'Публикация сейчас недоступна',true);return;}
    const current=publicationPayload(selected,platinum,quantity);
    if(!samePublication(publishConfirmation,current)){
      publishConfirmation=null;
      if(state.cached_inventory || selected.tradable!==true)remindStock();
      const review=await request('market_preview',{...current,action:'create',type:'sell'},'Проверяю цену и остаток');
      if(generation===navigationRevision && route==='items' && review?.ticket && samePublication(current,publicationPayload(selected,platinum,quantity))){
        publishConfirmation={...current,ticket:review.ticket,summary:review.summary};
      }
      return;
    }
    const {ticket}=publishConfirmation;
    publishConfirmation=null;
    publishing=true;
    try{
      const reply=await window.tenno.call('market_confirm',{ticket,confirmed:true});
      if(!reply?.ok)throw new Error(reply?.error||'WFM не подтвердил публикацию');
      applyMarketResult(reply.data);
    }catch(err){
      staleOrdersWarning=String(err?.message||err).slice(0,360);
      notice(staleOrdersWarning,true);
    }finally{publishing=false;}
  }
  async function orderAction(action,exchange=null){
    if(!['orders','overview'].includes(route)||!selectedOrder||busy)return;
    const generation=navigationRevision;
    if(staleOrdersWarning){notice(staleOrdersWarning,true);return;}
    if(action==='update' && !overviewOrderSaveReady){notice('Укажи корректные новые цену или количество',true);return;}
    const id=selectedOrder.id;
    const args={id,action};
    if(!exchange && action==='close' && confirmedOrder?.evidence)exchange=confirmedOrder.evidence;
    if(exchange)Object.assign(args,{exchange:exchange.exchange,actual_total:exchange.price});
    if(action==='update')args.platinum=Number(platinum);
    if(action==='update'||action==='close')args.quantity=Number(quantity);
    if(action==='visibility')args.visible=selectedOrder.visible===false;
    const signature=JSON.stringify(args);
    if(confirmedOrder?.signature!==signature)confirmed='';
    if(confirmed!==action){
      const review=await request('market_preview',args,'Сверяю ордер с WFM');
      if(generation!==navigationRevision)return;
      if(action==='reprice' && (page!=='Мои ордера'||tradeMode!=='orders'||!review?.advice))return;
      if((!review?.ticket && action!=='reprice') || selectedOrder?.id!==id ||
         (action==='update' && args.platinum!==Number(platinum)) ||
         (args.quantity!=null && args.quantity!==Number(quantity)))return;
      confirmedOrder={...review,signature,evidence:exchange,url:wfmItemUrl(selectedOrder)};
      confirmed=action;
      await tick();
      if(generation===navigationRevision && confirmed===action && !orderDialog.open)orderDialog.showModal();
      return;
    }
    if(!confirmedOrder?.ticket || !orderDialog.open)return;
    const ticket=confirmedOrder.ticket;
    cancelOrder();
    const result=await request('market_confirm',{ticket,confirmed:true},'Сверяю результат с WFM');
    if(result)applyMarketResult(result);
    else staleOrdersWarning=error||'Обнови список ордеров и проверь обмены на WFM.';
  }
  function cancelOrder(){
    confirmed='';confirmedOrder=null;orderDialog.close();
  }
  async function reviewExchange(){
    const match=closeSuggestion;
    if(!match||busy)return;
    const evidence=match.evidence;
    const expected=evidence?.quick_order;
    if(expected){
      if(staleOrdersWarning){notice(staleOrdersWarning,true);return;}
      if(!match.ticket){
        const review=await request('market_preview',{action:'close',id:match.id,desk:true,
          expected:$state.snapshot(expected),quantity:match.quantity,exchange:evidence.exchange,
          actual_total:evidence.price},'Сверяю обмен с WFM');
        if(closeSuggestion===match&&review?.ticket)closeSuggestion={...match,ticket:review.ticket,summary:review.summary};
        return;
      }
      closeSuggestion=null;
      const result=await request('market_confirm',{ticket:match.ticket,confirmed:true},'Сверяю результат с WFM');
      if(result)applyMarketResult(result);
      else staleOrdersWarning=error||'Обнови список ордеров и проверь обмены на WFM.';
      return;
    }
    closeSuggestion=null;
    const generation=await choosePage('orders');
    if(generation!==navigationRevision||route!=='orders')return;
    const order=orders.find(o=>o.id===match.id);
    if(!order){notice('Ордер изменился. Проверь историю обменов на WFM.',true);return;}
    pickOrder(order);
    quantity=match.quantity;
    await orderAction('close',match.evidence);
  }
  async function autoSwitch(){const x=await request('auto',{enabled:!state.auto},'Настраиваю автоучёт');if(x){state={...state,...x};if(!state.auto)closeSuggestion=null;notice(`Автоучёт: ${state.auto?'включён':'выключен'}`);}}
  let historyOffset=$state(0), historyTotal=$state(0), statsRevision=0;
  function clearStats(){
    statsRevision++;
    history=[];report=null;historyOffset=historyTotal=0;
  }
  async function fetchStats(offset=0,pageOnly=false){
    const revision=++statsRevision;
    const x=await request('stats',{period,offset:Number.isInteger(offset)?offset:0,limit:4,page_only:pageOnly===true},'Считаю историю обменов');
    if(revision!==statsRevision)return;
    if(!x){clearStats();return;}
    if(x.personal)report=x.personal;
    history=(x.history||[]).filter(e=>e?.event==='game_trade');
    historyOffset=x.offset||0;historyTotal=x.history_total??history.length;
  }
  async function copyFinanceDiagnostics(){
    if(!report){notice('Сначала обнови аналитику',true);return;}
    // Aggregate-only diagnostics: never copy players, names, WFM credentials or raw EE.log.
    const text=[
      'TENNO TRADE — диагностика учета',
      'Период: '+period,
      'Продаж подтверждено: '+(report.sales_count??0),
      'Покупок подтверждено: '+(report.purchases_count??0),
      'Выручка (пл.): '+(report.revenue??0),
      'Расходы (пл.): '+(report.expenses??0),
      'Неоднозначных обменов: '+(report.other??0),
      'Обменов без корректной суммы: '+(report.incomplete_trades??0),
      'Обращений WFM (не сделки): '+(report.inquiries_count??0),
      'Изменений ордеров (не сделки): '+(report.changed_orders_count??0),
      'Сохранившихся подтвержденных обменов в истории: '+historyTotal,
      'Источник подтверждения: EE.log; старые записи до запуска не перечитываются.'
    ].join('\n');
    try{await navigator.clipboard.writeText(text);notice('Диагностика учета скопирована');}
    catch{notice('Не удалось скопировать диагностику',true);}
  }
  async function marketStats(){const x=await request('market_week',{limit:10},'История закрытых ордеров WFM');if(x){market=x.items||[];scope=x.scope||'';notice(`Проанализировано предметов: ${x.scanned}`);}}
  async function saveCost(){const x=await request('cost_set',{name:basisName,value:basisValue},'Сохраняю себестоимость');if(x){notice(`Себестоимость сохранена: ${x.name}`);await fetchStats();}}
  async function setMarketStatus(next){const x=await request('wfm_status',{status:next},'Изменяю статус WFM');if(x)notice('Статус запрошен, ждём подтверждения WFM');}
  function applyScanner(status){
    if(!status)return;
    if(Array.isArray(status.roi) && status.roi.length===4 && status.roi.some((v,i)=>v!==savedRelicRoi?.[i]))
      savedRelicRoi=status.roi;
    relicAuto=status.enabled===true;
    relicAutoStage=status.state||'off';
    relicAutoError=status.error||'';
  }
  async function scanRelic(){
    // The scanner only reads Warframe in the foreground. Give the user a
    // moment to switch back after clicking the button in the main window.
    if(!isDesktop() || manualPending)return;
    manualPending=true;
    notice('Переключись в окно Warframe. Сканирование через 3 секунды.');
    try{
      await new Promise(resolve=>setTimeout(resolve,3000));
      const reply=await window.tenno.call('relic_scan',{game_only:true});
      if(!reply?.ok)throw new Error(reply?.error||'Нет ответа Python');
    }catch(error){notice(error.message,true);}
    finally{manualPending=false;}
  }
  async function toggleRelic(){
    const x=await request('relic_auto',{enabled:!relicAuto},'Автосканер реликвий');
    if(x){
      applyScanner(x);
      notice(x.error || (x.enabled?(x.running?'Автосканер включён':'Ожидание каталога WFM'):'Автосканер выключен'),!!x.error);
    }
  }
  async function saveRoi(roi){
    const x=await request('relic_roi',{roi},'Сохраняю область OCR');
    if(!Array.isArray(x?.roi))return false;
    savedRelicRoi=x.roi;
    return true;
  }
  let worldRequest=null, worldReceivedAt=null;
  async function fetchWorld(silent=false,reuseFresh=false){
    if(!isDesktop()){if(!silent)notice('Запусти Electron, веб-превью не подключено к Python',true);return null;}
    if(worldRequest)return worldRequest;
    const now=Date.now();
    clockNow=Math.floor(now/1000);
    // Only navigation can reuse the last complete feed. Manual and scheduled refreshes stay live.
    if(reuseFresh && worldReceivedAt!==null && now>=worldReceivedAt &&
       now-worldReceivedAt<60_000 && !worldStatus(farmWorld,clockNow))return world;
    worldReceivedAt=null;
    worldRefreshing=true;
    worldRequest=loadWorld(silent);
    try{return await worldRequest;}
    finally{worldRequest=null;worldRefreshing=false;}
  }
  async function loadWorld(silent){
    try{
      const result=await window.tenno.call('world',{});
      if(!result?.ok)throw new Error(result?.error||'Нет ответа Python');
      // Preserve verified, still-future deadlines on partial API responses.
      const incoming=result.data||{cycles:[],fissures:[]};
      const receivedAt=Date.now();
      // The farm projection uses the last Python feed, before UI fallback merging.
      farmWorld=incoming;
      // Chromium can throttle ticks while the window is covered. Never apply
      // new server deadlines to the old tick from before a phase change.
      clockNow=Math.floor(Date.now()/1000);
      world=mergeWorldSnapshots(world,incoming,clockNow);
      worldError=worldStatus(world,clockNow);
      if(!worldStatus(incoming,clockNow))worldReceivedAt=receivedAt;
      if(!silent && !worldError)notice('Мировые события обновлены');
      return world;
    }catch(e){
      const details=String(e?.message||'Сервер не ответил');
      const http=details.match(/(?:HTTP(?: Error)?)[\s:]*([0-9]{3})/i);
      worldError=http?`Сервер событий недоступен (HTTP ${http[1]})`:'Нет связи с сервером событий';
      // Fail in place: the old timers are guarded by their actual expiry.
      // A worldstate outage must not create a red app-wide WFM error toast.
      return null;
    }
  }
  async function copyReply(e){if(!e?.sender)return;try{await navigator.clipboard.writeText(`/w ${e.sender} Привет! Готов к обмену.`);notice('Ответ скопирован');}catch{notice('Не удалось скопировать',true);}}
  async function choosePage(id, target='', handoff=null){
    const next=routes.get(id);
    if(!next)return;
    const generation=++navigationRevision;
    goalLink=handoff;
    buildFarmId=target;
    // The order and inventory editors use the same inputs but have separate drafts.
    if((route==='items')!==(id==='items')){
      const previous={quantity,platinum};
      quantity=inactiveEditor.quantity;
      platinum=inactiveEditor.platinum;
      inactiveEditor=previous;
    }
    if(id!=='overview')closeOverviewOrder();
    route=id;
    keyword='';confirmed='';publishConfirmation=null;confirmedOrder=null;
    if(orderDialog?.open)orderDialog.close();
    if(workspaceElement)workspaceElement.scrollTop=0;
    if((id==='orders'||id==='overview')&&state.connected)await fetchOrders();
    if(generation!==navigationRevision)return generation;
    if(id==='deals')await fetchStats();
    if(next.world)await fetchWorld(false,true);
    if(id==='items' && isDesktop())window.tenno.call('mod_localization_start',{}).catch(()=>{});
    if(id==='overview' && !(world?.cycles||[]).length)await fetchWorld(true,true);
    return generation;
  }
  async function diagnosticsAction(action){
    if(!isDesktop() || diagnosticsBusy)return;
    diagnosticsBusy=true;
    try{
      const method={copy:'diagnosticsCopy',save:'diagnosticsSave',open:'diagnosticsOpen'}[action];
      const result=await window.tenno[method]();
      if(result?.ok){
        notice({copy:'Диагностический журнал скопирован',
                save:'Текстовый журнал сохранён',
                open:'Папка с журналом открыта'}[action]);
      }else if(!result?.cancelled)notice(result?.error||'Не удалось открыть диагностику',true);
    }catch{notice('Не удалось получить диагностический журнал',true);}
    finally{diagnosticsBusy=false;}
  }
  async function sound(){if(isDesktop())await window.tenno.test();}
  async function showWorldOverlay(){const r=await window.tenno.showWorldOverlay();if(!r?.ok)notice(r?.error||'Оверлей недоступен',true);}
  onMount(()=>{
    const wheelListener=installWorkspaceWheel(workspaceElement);
    const secondTicker=setInterval(()=>{clockNow=Math.floor(Date.now()/1000);},1000);
    const worldTicker=setInterval(()=>{if((route==='overview'||current.world||state.baro_reminders) && isDesktop())fetchWorld(true);},60_000);
    const inventoryPriceTicker=setInterval(()=>{if(page==='Инвентарь' && isDesktop())queueInventoryPrices(false);},5*60_000);
    if(!isDesktop()){notice('Запускай новый интерфейс через Electron');return ()=>{pager.stop();detailGeneration++;dismissStockToast();wheelListener.destroy();clearInterval(secondTicker);clearInterval(worldTicker);clearInterval(inventoryPriceTicker);};}
    window.tenno.ocrHotkeyGet?.().then(r=>{if(r?.ok)ocrKey=r.active?r.hotkey.replace('Control','Ctrl'):'клавиша недоступна';}).catch(()=>{});
    const resumeClocks=()=>{
      if(document.hidden)return;
      const deadline=nextCycleExpiry(world.cycles,clockNow);
      clockNow=Math.floor(Date.now()/1000);
      if(deadline!==null && deadline<=clockNow && (route==='overview'||current.world))void fetchWorld(true);
    };
    document.addEventListener('visibilitychange',resumeClocks);
    unsubs.push(()=>document.removeEventListener('visibilitychange',resumeClocks));
    unsubs.push(window.tenno.onHealth(x=>health={...health,...x}));
    unsubs.push(window.tenno.onTrade(x=>{
      if(!x.test)inquiries=[x,...inquiries].slice(0,80);
      if(x.banner!==false)notice(x.test?'Тестовое уведомление и звук':'Обращение WFM от '+x.sender);
    }));
    void configureGame();
    unsubs.push(window.tenno.onBackend(x=>{
      if(x.event==='game_history')gameSettings=x.value;
      if(x.event==='game_source_unlinked'){
        if(gameSettings)gameSettings={...gameSettings,linked:false};
        closeSuggestion=null;lastExchange=null;publishConfirmation=null;
      }
      if(x.event==='game_inventory'){
        applyInventory(x.value,x.changed);
        closePlanner();
        notice('Инвентарь обновлён по событию игры');
      }
      if(x.event==='inventory_changed' && x.observations && !x.automatic && gameSettings?.linked)
        gameSettings={...gameSettings,linked:false};
      if(['ready','valuation_changed','inventory_changed'].includes(x.event))queueValuation();
      if(page==='Цели' && ['price','relic_prices'].includes(x.event))
        window.dispatchEvent(new Event('goals-price'));
      if(page==='Цели' && ['game_trade','inventory_changed','orders_changed','sessions_changed','public_cache','relic_tables_changed'].includes(x.event))
        window.dispatchEvent(new Event('goals-refresh'));
      if(x.event==='ready'){
        const identityChanged=(Object.hasOwn(x.value??{},'username')&&state.username&&state.username!==x.value.username)||
          (state.connected===true&&x.value?.connected===false);
        if(identityChanged){
          syncRivens(rivenSession,[]);clearStats();
          closeSuggestion=null;lastExchange=null;publishConfirmation=null;inquiries=[];
        }
        state={...state,...x.value};applyScanner(x.value?.relic_auto);
      }
      if(x.event==='inventory_changed' && !x.automatic && selected && !(x.observations && ['sync_helper','import_inventory'].includes(busyCommand))){
        publishConfirmation=null;
        selected={...selected,publish_eligible:false,publish_block_reason:'Проверяем остаток…'};
        void loadSelectedDetail(selected);
      }
      if(['inventory_changed','orders_changed','game_trade'].includes(x.event))demandRevision++;
      if(x.event==='orders_changed'||x.event==='game_trade')publishConfirmation=null;
      if(x.event==='game_trade' && x.value?.sell_block_reason)
        state={...state,sell_block_reason:x.value.sell_block_reason};
      if((x.event==='orders_changed'||x.event==='game_trade') && prepared.length){
        preparedId='';confirmed='';
        preparedWarning=x.event==='game_trade'?'После обмена синхронизируй инвентарь заново':'Ордера изменились. Пересчитай план';
      }
      if((x.event==='orders_changed'||x.event==='game_trade') && salesPlan){
        confirmed='';
        salesPlan={...salesPlan,can_publish:false,warning:x.event==='game_trade'
          ?'После обмена синхронизируй инвентарь заново':'Ордера изменились. Пересчитай план'};
      }
      if(x.event==='orders_changed' && x.value){
        closeSuggestion=null;
        if(Array.isArray(x.value.orders)){
          orders=x.value.orders;state={...state,...x.value.state};overviewOrdersLoaded=true;
          selectedOrder=orders.find(o=>o.id===selectedOrder?.id)||null;
          if(overviewOrderOpen&&!selectedOrder)closeOverviewOrder();
        }
        staleOrdersWarning=x.value.refresh_warning||'';
        if(staleOrdersWarning)notice(staleOrdersWarning);
      }
      if(x.event==='public_cache'){
        if(x.value?.inventory)applyInventory(x.value.inventory);
        if(Array.isArray(x.value?.orders)){
          orders=x.value.orders;
          selectedOrder=orders.find(o=>o.id===selectedOrder?.id)||null;
        }
        if(x.value?.source==='ru' && selected?.ru_description_ready)modDescriptionStatus={...modDescriptionStatus,[selected.key]:''};
        if(x.value?.source!=='ru')notice(x.value?.source==='wfm'?'Справочник WFM готов (локальный кэш)':'Данные WFCD готовы (локальный кэш)');
      }
      if(x.event==='public_cache_error')notice(x.value?.message||'Данные справочника пока недоступны',true);
      if(x.event==='auth_success'){
        syncRivens(rivenSession,[]);clearStats();
        closeSuggestion=null;lastExchange=null;publishConfirmation=null;inquiries=[];
        notice(x.value);if(route==='deals')void fetchStats();
      }
      if(x.event==='price'){patchInventoryQuote(x.value);if(inventoryPriceErrors[x.value.key])delete inventoryPriceErrors[x.value.key];}
      if(x.event==='price_failed' && (selected?.key===x.value.key||inventoryRows.some(row=>row.key===x.value.key)))
        inventoryPriceErrors[x.value.key]=x.value?.message||'Не удалось получить цену WFM';
      if(x.event==='mod_ru_item' && x.value?.key){
        patchModText(x.value);
        modDescriptionStatus={...modDescriptionStatus,[x.value.key]:''};
      }
      if(x.event==='mod_ru_status')modRussianReady=x.value?.ready===true;
      if(x.event==='relic_auto_status')applyScanner(x.value);
      if(x.event==='relic' && x.value?.opening_id){
        if(x.value.pending){
          relicPending=true;
          relicOpening=x.value.opening_id;
          relicMatches=[];
        }else if(x.value.opening_id===relicOpening){
          relicPending=false;
          relicMatches=x.value.matches||[];
          void annotateRewards(window.tenno,relicOpening,relicMatches);
          const recognized=relicMatches.filter(r=>r?.slug||r?.nonmarket).length;
          notice(recognized?`Распознано наград: ${recognized} из ${relicMatches.length}`:
            'Не удалось прочитать названия наград. Проверь журнал реликвий.',!recognized);
        }
      }
      if(x.event==='relic_closed' && x.value?.opening_id===relicOpening){
        relicOpening=null;
        relicPending=false;
      }
      if(x.event==='relic_prices'){
        const {slug,market,opening_id}=x.value||{};
        if(slug&&market){
          if(relicOpening && opening_id===relicOpening)
            relicMatches=relicMatches.map(r=>r?.slug===slug?{...r,market}:r);
          if(relicContents?.rewards?.length){
            relicContents={...relicContents,rewards:relicContents.rewards.map(r=>r?.slug===slug?{...r,market}:r)};
          }
        }
      }
      if(x.event==='presence'){
        if(['ready','confirmed'].includes(x.value.name))marketStatus=x.value.detail;
        const status={ingame:'В игре',online:'Онлайн',invisible:'Невидимый',unknown:'Неизвестен'};
        notice('Статус WFM · '+(Object.hasOwn(status,x.value.detail)?status[x.value.detail]:x.value.detail));
      }
      if(x.event==='order_close_suggested' && !lastExchange?.quick_order && lastExchange?.order_id===x.value.id)
        closeSuggestion={...x.value,evidence:lastExchange};
      if(x.event==='game_trade'){
        lastExchange=x.value;
        const {quick_order,order_id,quantity,name}=x.value;
        closeSuggestion=quick_order&&quick_order.id===order_id?
          {id:order_id,quantity,name,evidence:x.value}:null;
        notice('Подтверждён игровой обмен: '+x.value.name);if(route==='deals')fetchStats();}
      if(x.event==='sessions_changed' && x.value==='loot_pending' && route!=='loot')
        notice('Подтверди награду в разделе «Фарм → Добыча»');
      if(x.event==='calendar_alert')notice(x.value);
      if(x.event==='calendar_settings')state={...state,baro_reminders:x.value};
      if(x.event==='notice')notice(x.value,true);
    }));
    unsubs.push(window.tenno.onNotice(x=>notice(x,true)));
    window.tenno.health().then(x=>health={...health,...x}).catch(()=>{});
    fetchWorld(true);
    request('status',{},'Подключение').then(async x=>{statusReadFailed=!x;if(x){state={...state,...x};applyScanner(x.relic_auto);}if(state.connected&&['overview','orders'].includes(route))await fetchOrders();});
    return ()=>{valuationRequest++;clearTimeout(valuationTimer);clearTimeout(expiryTimer);pager.stop();detailGeneration++;dismissStockToast();wheelListener.destroy();clearInterval(secondTicker);clearInterval(worldTicker);clearInterval(inventoryPriceTicker);for(const unsub of unsubs)unsub();};
  });
</script>
{#snippet engraving(path)}
  <svg class="archive-etch" aria-hidden="true" viewBox="0 0 24 24"><path d={path}/></svg>
{/snippet}

<svelte:head><title>TENNO TRADE · Desktop</title></svelte:head>
{#if salesPlan}
  <SalesPlanner data={salesPlan} busy={!!busy||publishing} connected={state.connected}
    confirmed={confirmed==='batch'} onplan={openPlanner} onpublish={publishPlan}
    onclose={closePlanner} onreset={()=>confirmed=''}/>
{/if}
{#if itemCardOpen && selected}
  <dialog class="tenno-item-dialog-backdrop" bind:this={itemDialog} aria-label={'Карточка: '+readable(selected)}
    onclick={e=>{if(e.target===e.currentTarget)void closeItemCard();}}
    oncancel={e=>{e.preventDefault();void closeItemCard();}}>
    <div class="tenno-item-dialog tt-item-dialog">
      <button class="tenno-item-dialog-close" onclick={closeItemCard} aria-label="Закрыть карточку">✕</button>
      {#if selected.category==='relics'}
        <div class="tenno-relic-dialog-body">
          <div class="tenno-relic-dialog-top">
            <span class="tenno-relic-dialog-art">{#if inventoryImageSource(selected,inventoryPicture)}<img src={inventoryImageSource(selected,inventoryPicture)} alt=""/>{/if}</span>
            <div><span class="tenno-relic-kicker">СОДЕРЖИМОЕ РЕЛИКВИИ</span><h2>{readable(selected)}</h2>
              <p>{relicContents?.state_ru||'Сведения об улучшении пока недоступны'}</p>
              {#if relicContents?.tier==='Requiem'}<p>{relicContents.source}</p>{/if}</div>
          </div>
          {#if relicContentsLoading}<div class="tenno-relic-feedback">Загружаю подтверждённую таблицу наград…</div>
          {:else if relicContentsError}<div class="tenno-relic-feedback">{relicContentsError}</div>
          {:else if relicContents?.rewards?.length}
            <div class="tenno-relic-rewards">
              {#each relicContents.rewards as reward,i}
                {@const quote = relicCardQuote(reward.market, Math.max(clockNow, Date.now()/1000))}
                <div class="tenno-relic-reward" class:tenno-relic-rare={reward.rarity==='Редкая'}>
                  {#if runeArt(reward)}<img width="30" height="30" src={runeArt(reward)} alt=""/>
                  {:else}<span class="tenno-relic-number">{i+1}</span>{/if}
                  <div>
                    <strong title={reward.name_en&&reward.name_en!==reward.name?reward.name_en:''}>{reward.name_ru||reward.name}</strong>
                    <small>{reward.rarity}</small>
                    <div class="tenno-relic-values">
                      <span class="tenno-relic-value" title={quote.value !== null ? 'Минимальная цена продажи на WFM' : 'Нет подтверждённой свежей цены WFM'}>
                        <img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="Платина"/>
                        <b>{quote.value??'—'}</b>{#if quote.label}<small>{quote.label}</small>{/if}
                      </span>
                      <span class="tenno-relic-value" title="Стоимость обмена на дукаты">
                        <img class="tenno-currency-icon tenno-currency-icon-ducat" src={ducatIcon} alt="Дукаты"/>
                        <b>{reward.ducats??'—'}</b>
                      </span>
                    </div>
                  </div>
                  <span class="tenno-relic-chance">{reward.chance==null?'—':`${reward.chance.toLocaleString('ru-RU')}%`}</span>
                </div>
              {/each}
            </div>
          {:else}<div class="tenno-relic-feedback">{relicContents?.state?`Для степени «${relicContents.state_ru}» таблица пока недоступна.`:'Не удалось точно определить улучшение реликвии. Не показываем шансы от другой степени.'}</div>{/if}
          {#if relicContents?.tier!=='Requiem'}<div class="tenno-relic-source">Источник: WFCD / официальные таблицы выпадения Warframe. Шансы относятся только к указанному улучшению.</div>{/if}
        </div>
      {:else if isMod(selected)}
        {#if modFrame.layout==='duo'}
          <ModDuoCard item={selected} title={readable(selected)} image={inventoryImageSource(selected,inventoryPicture)}
            lines={modCardDisplayLines} version={modCardVersion} presentation={modFrame}
            fusion={modCardFusion} rankFallback={modCardRankFallback} rankStage={modCardRankStage}
            polarity={modCardPolarity} drain={modCardDrain}/>
        {:else}
        <div class="tenno-mod-card" data-mod-theme={modCardTheme(selected)} data-mod-rank-stage={modCardRankStage} data-mod-frame={modFrame.layout} data-mod-family={modFrame.family} data-mod-rarity={modFrame.rarity} data-mod-top={modFrame.top}>
          <div class="tenno-mod-rank">
            {#if modCardPolarity}
              <span class="tenno-mod-polarity" role="img" title={`Полярность: ${modCardPolarity.name}`} aria-label={`Полярность: ${modCardPolarity.name}`}>{modCardPolarity.glyph}</span>
            {:else}
              {#if modFrame.layout==='legacy'}<span aria-hidden="true">✦</span>{:else if modCardDrain !== null}<span class="tenno-mod-polarity tenno-mod-unknown" aria-hidden="true">—</span>{/if}
            {/if}
            <span class="tenno-mod-rank-value">{selected.rank!=null?`РАНГ ${selected.rank}`:'МОД'}</span>
            {#if modCardDrain !== null}
              <span class="tenno-mod-drain" title="Затраты вместимости без учёта полярности слота" aria-label={`Затраты вместимости: ${modCardDrain}, без учёта полярности слота`}>{modCardDrain}</span>
            {:else}
              {#if modFrame.layout==='legacy'}<span aria-hidden="true">✦</span>{:else if !modCardPolarity}<span class="tenno-mod-drain tenno-mod-unknown" aria-hidden="true">—</span>{/if}
            {/if}
          </div>
          <div class="tenno-mod-image">
            <span aria-hidden="true">◇</span>
            {#if inventoryImageSource(selected,inventoryPicture)}
              <img src={inventoryImageSource(selected,inventoryPicture)} alt={readable(selected)}
                onload={inventoryImageLoaded} onerror={e=>inventoryImageError(e,selected,inventoryPicture)}/>
            {/if}
          </div>
          {#if modFrame.layout==='reference'}<div class="tenno-mod-crest" aria-hidden="true"></div>{/if}
          <div class="tenno-mod-copy">
            <div class="tenno-mod-name" class:tenno-mod-long-name={readable(selected).length>26}>{readable(selected)}</div>
            <div class="tenno-mod-stats" use:fitModDescription={modCardVersion} aria-label="Описание мода">
              {#each modCardDisplayLines as line,i (i)}<div class="tenno-mod-stats-line">{line}</div>{/each}
            </div>
          </div>
          <div class="tenno-mod-type">{modFrame.layout==='legacy'?'МОДИФИКАЦИЯ':modFrameTypeLabel(selected)}</div>
          {#if modCardFusion.length}
            <div class="tenno-mod-fusion" data-verified="true" aria-label={`Ранг модификации ${selected.rank} из ${selected.fusion_limit}`}>
              {#each modCardFusion as filled,i (i)}<span class:filled aria-hidden="true">◆</span>{/each}
            </div>
          {:else if modCardRankFallback.length}
            <div class="tenno-mod-fusion" data-verified="false" aria-label={`Ранг модификации ${selected.rank}, предел прокачки неизвестен`}>
              {#each modCardRankFallback as filled,i (i)}<span class:filled aria-hidden="true">◆</span>{/each}
            </div>
          {/if}
        </div>
        {/if}
      {:else}
        <div class="tenno-item-large-art">{#if inventoryImageSource(selected,inventoryPicture)}<img src={inventoryImageSource(selected,inventoryPicture)} alt={readable(selected)} onload={inventoryImageLoaded} onerror={e=>inventoryImageError(e,selected,inventoryPicture)}/>{:else}<span>◇</span>{/if}<h3>{readable(selected)}</h3></div>
      {/if}
      {#if selected.category!=='relics'}
      <div class="tenno-item-dialog-data">
        {#if !isMod(selected)}<h2>{readable(selected)}</h2>{/if}
        <p>В наличии: {selected.quantity} · {#if modFrame.family==='requiem'}Заряды: {modRequiemCharges(selected)===null?'не определены':`${modRequiemCharges(selected)} из 3`}{:else}Ранг: {selected.rank??'—'}{/if}</p>
        <div class="ux-price-pair tenno-item-market-strip"><div><span>Продажа</span><strong><span class="plat-inline">{#if platinumText(selected.sell)}<img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/><span>{platinumText(selected.sell)}</span>{:else}<span>—</span>{/if}</span></strong></div><div><span>Покупка</span><strong><span class="plat-inline">{#if platinumText(selected.buy)}<img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/><span>{platinumText(selected.buy)}</span>{:else}<span>—</span>{/if}</span></strong></div></div>
        <div class="ux-inventory-price-note" aria-live="polite">{#if inventoryPriceErrors[selected.key]}{inventoryPriceErrors[selected.key]}{:else if selected.price_checked}Цены на {stamp(selected.price_checked)}{:else if selected.market_link_slug}Проверяем предложения WFM…{:else}Нет подтверждённого товара WFM{/if}</div>
        <div class="ux-market-links"><a target="_blank" rel="noopener noreferrer" href={wikiLink(selected)}>WF WIKI ↗</a><a target="_blank" rel="noopener noreferrer" href={wfmItemUrl(selected)}>{hasExactWfmLink(selected)?'WFM ↗':'Найти на WFM ↗'}</a></div>
        <WfmQuickQuotes {platinumIcon} market={inventoryMarket} loading={inventoryMarketLoading} error={inventoryMarketError}/>
        <button class="ux-full" onclick={closeItemCard}>Закрыть карточку</button>
      </div>
      {/if}
    </div>
  </dialog>
{/if}
<div class="tenno-window-titlebar tt-titlebar" class:tt-native={isDesktop()} aria-label="Заголовок окна Tenno Trade">
  <img class="tt-title-brand" src="./wukong/navigation/wordmark.svg" alt="TENNO TRADE" draggable="false"/>
  {#if error || busy || info}
    <details class="tt-notice" class:tt-error={!!error}>
      <summary title={error||busy||info} aria-label={'Сообщение приложения: '+(error||busy||info)}><span role="status">{error||busy||info}</span></summary>
      <div class="tt-notice-body">{error||busy||info}{#if error}<button onclick={()=>error=''} aria-label="Скрыть ошибку">×</button>{/if}</div>
    </details>
  {/if}
  <div class="tt-title-account"><span class:online={state.connected} class="tt-account-status">{wfmLoginLabel}</span><strong>{state.username||'Гость'}</strong>
    {#if !state.connected}<button onclick={login}>Войти в WFM</button>{:else}<button onclick={logout}>Выйти</button>{/if}
  </div>
</div>
<div id="tenno-archive" class="shell tt-archive" class:wukong-overview={page==='Обзор'} class:ux-workspace={['Инвентарь','Мои ордера','Аналитика'].includes(page)} class:inventory-story={page==='Инвентарь'} data-wukong-scene={page}>
  <aside class="sidebar">
    <div class="brand"><span class="brand-mark" aria-hidden="true"></span><div class="brand-name"><img src="./wukong/navigation/wordmark.svg" alt="TENNO TRADE" draggable="false"/><em>by Monkeyking</em></div></div>
    <nav aria-label="Разделы приложения">
      {#each sections as item}
        <button data-section={item.id} class:active={current.section===item}
          aria-current={current.section===item?'page':undefined}
          onclick={()=>choosePage(item.tabs?.[0].id ?? item.id)}>
          <svg class="tt-nav-icon" aria-hidden="true" viewBox="0 0 24 24"><use href={'./wukong/archive/navigation.svg#tt-'+item.icon}/></svg>
          {item.label}
        </button>
      {/each}
    </nav>
  </aside>
  <main class="workspace" bind:this={workspaceElement}>
    <div class="pagehead" class:home-nav={current.section.id==='home'}>
      <h1>{current.section.label}</h1>
      {#if current.section.tabs}
        <nav class="tenno-analytics-switch" class:tt-settings-nav={current.section.id==='settings'} aria-label={current.section.label}>
          {#each current.section.tabs as tab}
            <button data-route={tab.id} class:active={route===tab.id} aria-current={route===tab.id?'page':undefined}
              onclick={()=>choosePage(tab.id)}>
              {#if tab.path}<svg viewBox="0 0 24 24" aria-hidden="true"><path d={tab.path}/></svg>{/if}
              {tab.label}
            </button>
          {/each}
        </nav>
      {/if}
      {#if route==='items'}
        <div class="tt-header-actions">
          <button onclick={helperSync} disabled={!!busy} title="Получить свежий инвентарь из Warframe">↻ Синхронизировать</button>
          <button onclick={prices} disabled={!!busy}>↻ Обновить цены</button>
        </div>
      {/if}
    </div>
    {#if page==='Обзор'}
      <header class="wukong-hero" aria-label="Торговый центр Tenno Trade">
        <div class="hero-art" aria-hidden="true"><img class="hero-warrior" src="./wukong/hero/wukong-hero.webp" alt=""/><span class="hero-ornament"></span></div>
        <div class="hero-copy"><h1>Торговый центр</h1>
          <button class="tt-open-market" onclick={()=>choosePage('market','',{focus:'market-search'})}>
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="8" cy="8" r="5.2"/><path d="m12 12 5 5"/></svg>
            Найти цену на рынке
          </button>
          <div class="hero-line" aria-hidden="true"></div>
        </div>
      <div class="command-stats" aria-label="Основные показатели торговли">
        <button class="command-stat stat-inventory" onclick={()=>choosePage('items')} title="Открыть инвентарь">
          <span class="stat-icon-wrap" aria-hidden="true"><img src="./wukong/ui/stat-inventory.svg" alt=""/></span>
          <span class="stat-copy"><span class="stat-label">В инвентаре</span><strong>{metrics.inventory ?? '—'}</strong><small>Инвентарь <span aria-hidden="true">↗</span></small></span>
          <span class="stat-glimmer" aria-hidden="true"></span>
        </button>
        <button class="command-stat stat-orders" onclick={()=>choosePage('orders')} title="Открыть мои ордера">
          <span class="stat-icon-wrap" aria-hidden="true"><img src="./wukong/ui/stat-orders.svg" alt=""/></span>
          <span class="stat-copy"><span class="stat-label">Активные ордера</span><strong>{metrics.active ?? '—'}</strong><small>Warframe Market <span aria-hidden="true">↗</span></small></span>
          <span class="stat-glimmer" aria-hidden="true"></span>
        </button>
        <button class="command-stat stat-inquiries" onclick={()=>choosePage('valuation')} title={metrics.priced===null?'Открыть аналитику инвентаря':`Покрытие ценами WFM: ${metrics.priced} из ${inventoryStats.totalItems}. Открыть оценку.`}>
          <span class="stat-icon-wrap" aria-hidden="true"><img src="./wukong/ui/stat-inquiries.svg" alt=""/></span>
          <span class="stat-copy"><span class="stat-label">{homeQuoteLabel(metrics,inventoryStats)}</span><strong>{metrics.priced ?? '—'}</strong><small>Предметов с ценой WFM <span aria-hidden="true">↗</span></small></span>
          <span class="stat-glimmer" aria-hidden="true"></span>
        </button>
      </div>
      </header>
    {/if}
    {#if closeSuggestion}
      {@const trade=closeSuggestion.evidence}
      {@const listing=trade.quick_order}
      <div class="exchange-suggestion" role="status">
        <span title={closeSuggestion.summary}>{trade.player} · {closeSuggestion.name} · {closeSuggestion.quantity} шт. · {trade.price} пл.
          {#if listing}· {listing.type==='sell'?'Продажа':'Покупка'} · Остаток {listing.quantity} → {listing.quantity-closeSuggestion.quantity}{/if}</span>
        <button onclick={reviewExchange} disabled={!!busy||publishing}>
          {closeSuggestion.ticket?'Подтвердить':listing?.quantity>closeSuggestion.quantity?'Уменьшить на WFM':'Закрыть на WFM'}
        </button>
        <button aria-label="Скрыть предложение закрытия" onclick={()=>closeSuggestion=null}>×</button>
      </div>
    {/if}
    {#if page==='Обзор'}
      <div class="command-columns">
        <div class="command-primary-column">
          <section class="tt-home-step" data-tone={nextHomeStep.tone} aria-label="Инвентарь: состояние и следующий шаг">
            <svg viewBox="0 0 24 24" aria-hidden="true"><use href="./wukong/archive/navigation.svg#tt-inventory"/></svg>
            <div><h2>{nextHomeStep.title}</h2><p>{nextHomeStep.detail}</p></div>
            {#if syncError && failedImport}<button onclick={chooseInventoryFile} disabled={!!busy||publishing}>Выбрать JSON</button>
            {:else if syncError}<button onclick={helperSync} disabled={!!busy||publishing}>Повторить</button>
            {:else if nextHomeStep.route}<button onclick={()=>choosePage(nextHomeStep.route)}>{nextHomeStep.action} <span aria-hidden="true">→</span></button>{/if}
          </section>
          <section class="command-panel order-preview"><div class="command-panel-title"><h2><span class="section-icon">▣</span> Активные ордера <span class="count-pill">{metrics.active ?? '—'}</span></h2><button class="text-link" onclick={()=>choosePage('orders')}>Все ордера →</button></div>
            <div class="overview-table-scroll"><table class="overview-table"><thead class:tt-empty-order-head={!activeOrders.length}><tr><th>ПРЕДМЕТ</th><th>ТИП</th><th>КОЛ-ВО</th><th>ЦЕНА</th><th>СТАТУС</th><th></th></tr></thead><tbody>
              {#each activeOrders.slice(0,5) as o (o.id)}
                <tr class:overview-order-active={overviewOrderOpen&&selectedOrder?.id===o.id}
                    class="overview-order-row" role="button" tabindex="0"
                    aria-label={`Ордер ${readable(o)}. ${overviewOrderOpen?'Выбрать одним нажатием':'Открыть двойным нажатием'}`}
                    title={overviewOrderOpen?'Нажми один раз для выбора ордера':'Дважды нажми для открытия ордера'}
                    onclick={()=>clickOverviewOrder(o)} ondblclick={()=>showOverviewOrder(o)}
                    onkeydown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();showOverviewOrder(o);}}}>
                  <td class="order-name" title={orderLabel(o)}>{orderLabel(o)}</td><td><span class:buy={o.type==='buy'} class="order-type">{orderSide(o)}</span></td><td>{o.quantity??'—'}</td><td class="gold-number"><span class="plat-inline">{#if platinumText(o.platinum)}<img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/><span>{platinumText(o.platinum)}</span>{:else}<span>—</span>{/if}</span></td><td><span class:disabled={o.visible===false} class="order-badge">{o.visible===false?'Скрыт':'Активен'}</span></td>
                  <td><button class="mini-order" aria-label={'Открыть ордер: '+orderLabel(o)} title="Показать ордер"
                    onclick={e=>{e.stopPropagation();showOverviewOrder(o);}}
                    ondblclick={e=>{e.stopPropagation();showOverviewOrder(o);}}
                    ><svg aria-hidden="true" focusable="false" width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M3 13 13 3M5 3h8v8"/></svg></button></td>
                </tr>
              {:else}<tr><td colspan="6" class="overview-empty">{homeOrdersText(state.connected,knownOrders,staleOrdersWarning,busyCommand==='orders',homeOrdersFailed)}</td></tr>{/each}
            </tbody></table></div><div class="panel-bottom"><span>{activeOrders.length?(overviewOrderOpen?'Нажми на строку для смены предмета':'Двойной щелчок — открыть ордер'):state.connected?'Источник: личные ордера WFM':'Для просмотра публичных цен вход не нужен'}</span><button onclick={fetchOrders} disabled={!!busy||!state.connected}>↻ Обновить</button></div>
          </section>
          <section class="command-panel activity-preview"><div class="command-panel-title"><h2><span class="section-icon">◉</span> Последняя активность</h2><span class="subtle-label">Текущий запуск</span></div><div class="activity-list">
            {#each feed.slice(0,5) as ev}<div class="activity-entry"><span class:error={ev.error} class="activity-marker">{ev.error?'!':'✓'}</span><span class="activity-time">{ev.when}</span><span class:error={ev.error} class="activity-message">{ev.message}</span></div>
            {:else}<div class="overview-empty">Новых событий пока нет</div>{/each}
          </div></section>
        </div>
        <div class="command-secondary-column">
          {#if overviewOrderOpen && selectedOrder}
            {#key selectedOrder.id}
              <section class="command-panel overview-order-panel overview-order-enter" aria-label={`Мини-панель ордера ${readable(selectedOrder)}`}>
                <div class="command-panel-title overview-order-title">
                  <h2><span class="section-icon">✎</span> Ордер</h2>
                  <div class="overview-order-head-meta" aria-label="Тип и ранг ордера">
                    <span class="overview-order-head-tag"><span>Тип</span><strong>{selectedOrder.type==='sell'?'Продажа':selectedOrder.type==='buy'?'Покупка':selectedOrder.type?.toUpperCase()||'—'}</strong></span>
                    <span class="overview-order-head-tag"><span>Ранг</span><strong>{fmt(selectedOrder.rank)}</strong></span>
                  </div>
                  <button class="overview-order-close" title="Закрыть ордер и вернуть таймеры" aria-label="Закрыть ордер и показать таймеры" onclick={closeOverviewOrder}>✕</button>
                </div>
                <div class="overview-order-body">
                  <div class="overview-order-identity"><strong title={orderLabel(selectedOrder)}>{orderLabel(selectedOrder)}</strong><span class="order-badge" class:disabled={selectedOrder.visible===false}>{selectedOrder.visible===false?'Скрыт':'Активен'}</span></div>
                  <div class="overview-order-metrics" aria-label="Цена и количество ордера — можно изменить">
                    <div>
                      <label for="overview-order-price-input">{lotLabel(selectedOrder)}</label>
                      <div class="overview-order-edit-metric">
                        <img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/>
                        <input id="overview-order-price-input" aria-label="Цена ордера в платине" type="number" inputmode="numeric" min="1" max="900000" step="1" bind:value={platinum} oninput={()=>{confirmed='';}} disabled={!!busy}/>
                      </div>
                    </div>
                    <div>
                      <label for="overview-order-quantity-input">Количество</label>
                      <div class="overview-order-edit-metric">
                        <input id="overview-order-quantity-input" aria-label="Количество товара в ордере" type="number" inputmode="numeric" min="1" max="9999" step="1" bind:value={quantity} oninput={()=>{confirmed='';}} disabled={!!busy}/>
                        <span class="overview-order-unit">шт.</span>
                      </div>
                    </div>
                  </div>
                  {#if staleOrdersWarning}<p class="ux-warning" role="status">{staleOrdersWarning}</p><button class="outline" onclick={fetchOrders} disabled={!!busy}>Обновить список ордеров</button>{/if}
                  <button class="overview-order-primary" onclick={()=>orderAction('update')} disabled={!!staleOrdersWarning||!!busy||!overviewOrderSaveReady}>{confirmed==='update'?'Подтвердить сохранение':'Сохранить изменения'}</button>
                  {#if confirmed==='update'}<p class="overview-order-save-warning" role="status">Повтори нажатие, чтобы отправить изменения на WFM.</p>{/if}
                  <div class="overview-order-secondary-actions">
                    <button onclick={()=>orderAction('close')} disabled={!!staleOrdersWarning||!!busy}>{confirmed==='close'?'Подтвердить обмен':'Отметить обмен'}</button>
                    <button class="danger" onclick={()=>orderAction('delete')} disabled={!!staleOrdersWarning||!!busy}>{confirmed==='delete'?'Подтвердить удаление':'Удалить ордер'}</button>
                  </div>
                  <a class="overview-order-market" href={wfmItemUrl(selectedOrder)} target="_blank" rel="noreferrer">Открыть на Warframe Market ↗</a>
                  <p class="overview-order-safety">Операции WFM требуют подтверждения. Повторной отправки при ошибке нет.</p>
                </div>
                <div class="overview-sync-actions"><button class="overview-sync-button" onclick={helperSync} disabled={!!busy} title="Получить свежий инвентарь из Warframe">↻ Синхронизировать инвентарь</button></div>
              </section>
            {/key}
          {:else}
          <section class="command-panel cycles-preview"><div class="command-panel-title"><h2><span class="section-icon">◌</span> Таймеры циклов планет</h2><button class="text-link" onclick={()=>choosePage('events')}>Все события →</button></div><div class="cycle-list">
            {#each overviewCycles as cycle (cycle.key)}
              <div class="cycle-card" class:cycle-unavailable={!cycle.available} class:cycle-cambion={cycle.key==='cambion'}>
                <img class="cycle-icon" src={cycle.icon} alt="" width="52" height="52" loading="eager" draggable="false"/>
                <div class="cycle-details" title={cycle.subtitle||''}>
                  <div class="cycle-head"><strong>{cycle.name}</strong>
                    {#if cycle.available}
                      {@const phase=cycleStateBadge(cycle.state)}
                      <span class={`cycle-state cycle-state-${phase.tone}`} aria-label={`Состояние ${cycle.name}: ${phase.label}`}>
                        <span class="cycle-state-icon" aria-hidden="true">{phase.icon}</span><span>{phase.label}</span>
                      </span>
                    {:else}
                      <span class="cycle-state cycle-state-missing" aria-label={`Нет данных о фазе ${cycle.name}`}>—</span>
                    {/if}
                  </div>
                  <div class="cycle-timer" aria-label={`До смены цикла ${cycle.name}: ${cycle.available?cycleRemaining(cycle.expiry):'нет данных'}`}>{cycle.available?cycleRemaining(cycle.expiry):'—'}</div>
                  {#if !cycle.available}<div class="cycle-caption">Нет свежих данных</div>{/if}
                </div>
              </div>
            {/each}
          </div><div class="cycle-panel-footer">
            <span class:cycle-warning={!!(worldError||worldStatus(world,clockNow))}>{worldError||worldStatus(world,clockNow)||(worldRefreshing?'Проверка циклов…':'Обновляется автоматически')}</span>
            <div class="cycle-panel-actions">
              <button class="cycle-refresh-button" onclick={()=>fetchWorld()} disabled={worldRefreshing||!!busy}>↻ Обновить</button>
              <button class="overview-sync-button" onclick={helperSync} disabled={!!busy} title="Получить свежий инвентарь из Warframe">↻ Синхронизировать инвентарь</button>
            </div>
          </div></section>
          {/if}
        </div>
      </div>
    {:else if page==='Цели'}
      {#await import('./features/goals/Goals.svelte')}
        <p>Открываю цели…</p>
      {:then screen}
        <screen.default onopen={openGoalAction}/>
      {:catch}
        <p role="alert">Не удалось открыть цели. Перезапусти приложение.</p>
      {/await}
    {:else if page==='Инвентарь'}
      <div class="ux-page tt-inventory" aria-label="Мой инвентарь">
        <div class="ux-actionbar">
          <div class="ux-search"><span aria-hidden="true">⌕</span><input placeholder="Название предмета, мода или реликвии…" aria-label="Поиск по инвентарю" bind:value={keyword} oninput={()=>inventoryPage=0}/></div>
          <div class="ux-list-tools tt-inv-sort"><label>Сортировка <select bind:value={inventorySort} onchange={()=>inventoryPage=0}><option value="name">Название А–Я</option><option value="quantity">Количество ↓</option><option value="sell">Цена продажи ↓</option><option value="buy">Цена покупки ↓</option></select></label></div>
          <button class="ux-gold-button" onclick={()=>openPlanner()} disabled={!!busy||publishing}>✦ Планировщик продаж</button>
          <button onclick={()=>plan('requiem')} disabled={!!busy}>Реквиемы</button>
        </div>
        <div class="ux-filter-strip" aria-label="Категории предметов">
          {#each categories as c (c[0])}
            <button
              type="button"
              class="ux-category-tab"
              class:active={category===c[0]}
              aria-label={c[1]}
              aria-pressed={category===c[0]}
              title={c[1]}
              onclick={()=>{category=c[0];detailGeneration++;pendingDetailKey=null;selected=null;inventoryPage=0;itemCardOpen=false;}}
            >
              <svg class="ux-category-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d={c[2]}/></svg>
              <span class="ux-category-label"><span>{c[1]}</span></span>
            </button>
          {/each}
        </div>
        {#if prepared.length}
          <section class="ux-feature-panel ux-plan-panel"><div class="ux-section-head"><div><span class="ux-heading-symbol">✧</span><h2>Подготовленные объявления</h2><span class="ux-counter">{prepared.length}</span></div><button class="ux-gold-button" onclick={publishPlan} disabled={!state.connected||!!busy||!preparedId||!!preparedWarning||!!state.sell_block_reason}>{confirmed==='batch'?'Подтвердить публикацию':'Опубликовать подбор'}</button></div>
            {#if preparedWarning || state.sell_block_reason}<p class="ux-warning" role="status">{preparedWarning || state.sell_block_reason}</p>{/if}
            {#if preparedKind==='requiem' && skipped.some(d=>String(d.reason||'').startsWith('Заряды не удалось'))}
              <p class="ux-warning">Часть Реквием-модов пропущена: заряды не определены из инвентаря. Остальные можно выставить одним подтверждением. Отдельно проверять каждый мод не требуется.</p>
            {/if}
            <div class="ux-plan-items">{#each prepared as d}<div><span>{tradeName(d)} · Продажа{variantText(d)?' · '+variantText(d):''}</span><span>{d.quantity} шт. × {d.platinum_per_unit} пл.</span><strong><span class="plat-inline">{#if platinumText(d.platinum_total)}<img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/><span>{platinumText(d.platinum_total)}</span>{:else}<span>—</span>{/if}</span></strong></div>{/each}</div>
          </section>
        {/if}
        <div class="ux-dual-layout">
          <section class="ux-feature-panel ux-list-panel">
            <div class="tt-grid-info" aria-label="Сведения об инвентаре"><span>В выборке <b>{metrics.inventory===null?'—':inventoryMatchingCount}</b></span><span>В инвентаре <b>{metrics.inventory ?? '—'}</b></span><span>С ценой <b>{metrics.priced===null?'—':inventoryPricedCount}</b></span><span class="tt-grid-status" class:ux-warning={nextHomeStep.tone==='warn'} role="status">{nextHomeStep.title} · {nextHomeStep.detail}</span>
              <button class="text-link" onclick={chooseInventoryFile} disabled={!!busy||publishing} title="Импортировать локальный снимок inventory.json">Открыть JSON</button></div>
            <div class="ux-card-grid ux-inventory-only-cards" bind:this={inventoryGridElement}>
              {#each inventoryRows as row (row.key)}
                <button class="ux-item-tile" class:selected={selected?.key===row.key} onclick={()=>focusItem(row)} ondblclick={()=>openItemCard(row)}>
                  <span class="ux-thumb" class:ux-mod-thumb={isMod(row)}>{#if inventoryImageSource(row, inventoryPicture)}<img src={inventoryImageSource(row, inventoryPicture)} alt="" loading="lazy" onload={inventoryImageLoaded} onerror={e=>inventoryImageError(e,row,inventoryPicture)}/>{:else}◇{/if}</span>
                  <strong title={readable(row)}>{readable(row)}</strong>
                  <span class="tt-stock" aria-label={'В наличии: '+row.quantity}>×{row.quantity}</span>
                  <span class="ux-tile-meta">{isMod(row)&&row.rank!=null && row.category!=='requiem'?'Ранг '+row.rank:inventoryTypeLabel(row)}</span>
                  <span class="ux-tile-price">{#if row.sell!=null}<span class="ux-price-label">SELL</span><span class="plat-inline plat-inline-compact"><img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/><span>{platinumText(row.sell)}</span></span>{:else}{row.price_checked?'Нет предложений':inventoryPriceErrors[row.key]?'Ошибка цены WFM':row.market_link_slug?'Цена обновляется…':'Нет товара WFM'}{/if}</span>
                </button>
              {:else}<div class="ux-empty-state" role="status">{inventoryEmptyText(state,inventoryPending,inventoryPageError,!!syncError)}</div>{/each}
            </div>
            {#if inventoryTotalPages>1}
              <div class="ux-inventory-pagination">
                <button class="ux-gold-button" disabled={inventoryPending||inventoryCurrentPage===0} onclick={()=>inventoryNavigate(-1)}>← Назад</button>
                <small>Страница {inventoryCurrentPage+1} из {inventoryTotalPages}</small>
                <button class="ux-gold-button" disabled={inventoryPending||inventoryCurrentPage===inventoryTotalPages-1} onclick={()=>inventoryNavigate(1)}>Далее →</button>
              </div>
            {/if}
          </section>
          <aside class="ux-feature-panel ux-context-panel ux-inventory-context-compact">
            {#if selected}
              <div class="tt-sale-scroll">
            <div class="ux-section-head"><div><span class="ux-heading-symbol">✧</span><h2 class="ux-inventory-selected-title" title={selected?itemName(selected):'Выбери предмет'}>{selected?itemName(selected):'Выбери предмет'}</h2></div></div>
              <div class="ux-context-title ux-inventory-product-card" class:tt-mod-preview={isMod(selected)} data-rarity={isMod(selected)?modFrame.rarity:undefined}>
                <button class="ux-context-art ux-inventory-open-card" type="button" onclick={()=>openItemCard(selected)}
                  aria-label={selected.category==='relics'?'Открыть награды реликвии':'Открыть карточку '+itemName(selected)}>
                  {#if inventoryImageSource(selected, inventoryPicture)}
                    <img src={inventoryImageSource(selected, inventoryPicture)} alt="" onload={inventoryImageLoaded} onerror={e=>inventoryImageError(e,selected,inventoryPicture)}/>
                  {:else}◈{/if}
                  <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2 7V2h5m2 0h5v5m0 2v5H9m-2 0H2V9" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>
                </button>
                <div class="ux-inventory-product-info">
                  {#if isMod(selected)}
                    <div class="ux-inventory-mod-meta">
                      {#if modFrame.family==='requiem'}<b>Заряды: {modRequiemCharges(selected)===null?'—':`${modRequiemCharges(selected)}/3`}</b>{:else if selected.rank!=null}<b>✦ Ранг {selected.rank}</b>{/if}
                    </div>
                    {#if (Array.isArray(selected.stats) && selected.stats.length>0) || String(selected.description||'').trim()}
                      <p class="ux-inventory-product-description ux-inventory-mod-effect">{modCardDisplayLines.join(' • ')}</p>
                    {/if}
                  {:else}
                    <p class="ux-inventory-product-description" title={itemDescription(selected)}>{itemDescription(selected)}</p>
                  {/if}
                  <small class="ux-inventory-product-stock">В наличии: <b>{selected.quantity}</b> шт.</small>
                  {#if modFrame.family==='requiem' && modRequiemCharges(selected)===null}
                    <small class="ux-warning">Заряды Реквием-мода не определены. WFM может потребовать их при создании ордера; 3/3 автоматически не подставляются.</small>
                  {/if}
                </div>
              </div>
                <div class="ux-detail-body ux-inventory-sale-detail">
                {#if inventoryPriceErrors[selected.key] || selected.price_scope==='visible' || !selected.market_link_slug}
                  <div class="ux-inventory-price-note" role="status">{inventoryPriceErrors[selected.key] || (!selected.market_link_slug?'Нет соответствия на WFM':'Цена включает офлайн-ордера')}</div>
                {/if}
                <WfmQuickQuotes {platinumIcon} market={inventoryMarket} loading={inventoryMarketLoading} error={inventoryMarketError}/>
                {#if selected.price_reference_only}<p class="ux-warning ux-inventory-sale-warning">Только справочная цена</p>{/if}
                  <div class="ux-market-links ux-inventory-sale-links"><a target="_blank" rel="noopener noreferrer" href={wikiLink(selected)}>WF WIKI ↗</a><a target="_blank" rel="noopener noreferrer" href={wfmItemUrl(selected)}>{hasExactWfmLink(selected)?'WFM ↗':'Найти на WFM ↗'}</a></div>

                </div>
              </div>
              <div class="ux-inventory-sale-actions tt-sale-footer">
                <div class="ux-inventory-sale-metrics ux-inventory-unified-metrics" aria-label="Цена и количество">
                  <div>
                    <label for="inventory-sale-platinum">Цена за шт., пл.</label>
                    <div class="ux-inventory-editable-value">
                      <img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/>
                      <input id="inventory-sale-platinum" aria-label="Цена продажи в платине" type="number" min="1" max="900000" step="1" inputmode="numeric" bind:value={platinum} oninput={()=>{salePriceEdited=true;publishConfirmation=null;}} disabled={!!busy}/>
                    </div>
                  </div>
                  <div>
                    <label for="inventory-sale-quantity">Количество</label>
                    <div class="ux-inventory-editable-value">
                      <input id="inventory-sale-quantity" aria-label="Количество товара для продажи" type="number" min="1" max={Math.max(1,selected.quantity)} step="1" inputmode="numeric" bind:value={quantity} oninput={()=>{publishConfirmation=null;}} disabled={!!busy}/>
                      <span class="ux-inventory-quantity-unit">шт.</span>
                    </div>
                  </div>
                </div>
                {#if Number.isSafeInteger(platinum) && platinum>0 && Number.isSafeInteger(quantity) && quantity>1}
                  <output class="tt-sale-total" for="inventory-sale-platinum inventory-sale-quantity" aria-label="Сумма продажи">
                    {quantity} × {platinum} пл. <strong>{(platinum*quantity).toLocaleString('ru-RU')} пл.</strong>
                  </output>
                {/if}
                  {#if publicationConfirmed}<small class="order-explain">{publishConfirmation.summary}</small>{/if}
                  <button class="ux-gold-button ux-full" onclick={publish} disabled={!inventoryPublishReady} title={inventoryPublishReason||'Готово к публикации'}>{publicationConfirmed?`Подтвердить: ${publishConfirmation.quantity} шт. × ${publishConfirmation.platinum} пл.`:savedView?'Продажа после синхронизации':'Выставить на продажу'}</button>
                  {#if inventoryPublishReason && !savedView}<small class="ux-warning">{inventoryPublishReason}</small>{/if}
              </div>
            {:else}
              <div class="ux-context-empty"><div class="ux-empty-emblem">◇</div><h3>Выбери карточку</h3><p>Двойной щелчок откроет подробности.</p></div>
            {/if}
          </aside>
        </div>
      </div>
    {:else if page==='Мои ордера'}
      <div class="ux-page tt-orders" aria-label="Управление ордерами">
        {#if tradeMode==='rivens'}
          {#await import('./features/rivens-contracts/Rivens.svelte')}
            <p role="status">Загружаю…</p>
          {:then screen}
            <screen.default session={rivenSession} storageError={rivenSaveError} onImport={chooseInventoryFile} busy={!!busy||publishing}/>
          {:catch}
            <p role="alert">Не удалось загрузить раздел. Перезапусти приложение.</p>
          {/await}
        {:else if tradeMode==='market'||tradeMode==='history'}
          {#await import('./MarketTerminal.svelte')}
            <p role="status">Загружаю…</p>
          {:then screen}
            <screen.default {state} {busy} focusSearch={goalLink?.focus==='market-search'} historyMode={tradeMode==='history'} initialTarget={goalLink?.route==='market' ? goalLink : null} onresult={applyMarketResult}/>
          {:catch}
            <p role="alert">Не удалось загрузить раздел. Перезапусти приложение.</p>
          {/await}
        {:else}
        <div class="ux-actionbar"><div class="ux-search"><span aria-hidden="true">⌕</span><input aria-label="Поиск ордеров" placeholder="Поиск по названию предмета…" bind:value={keyword}/></div><button class="ux-gold-button" onclick={fetchOrders} disabled={!!busy||!state.connected}>↻ Обновить ордера</button><button onclick={()=>choosePage('market')}>+ Новый ордер</button></div>
        {#if staleOrdersWarning}<p class="ux-warning" role="status">{staleOrdersWarning} <a href="https://warframe.market/" target="_blank" rel="noreferrer">WFM ↗</a></p>{/if}
        <div class="ux-mini-stats ux-orders-stats"><div><span>ВСЕГО ОРДЕРОВ</span><strong>{knownOrders?orders.length:'—'}</strong></div><div><span>НА ПРОДАЖУ</span><strong>{knownOrders?totals.sell:'—'}</strong></div><div><span>НА ПОКУПКУ</span><strong>{knownOrders?totals.buy:'—'}</strong></div><div><span>СКРЫТЫЕ</span><strong>{knownOrders?totals.hidden:'—'}</strong></div></div>
        <div class="ux-dual-layout">
          <section class="ux-feature-panel ux-list-panel">
            <div class="ux-section-head"><div><span class="ux-heading-symbol">⇄</span><h2>Мои объявления WFM</h2><span class="ux-counter">{knownOrders?visibleOrders.length:'—'}</span></div><span class="ux-head-hint">Обновление по запросу</span></div>
            <div class="ux-tabs" role="group" aria-label="Фильтры ордеров">{#each [['all','Все'],['sell','Продажа'],['buy','Покупка'],['hidden','Скрытые']] as f}<button class:active={orderFilter===f[0]} onclick={()=>orderFilter=f[0]}>{f[1]}</button>{/each}</div>
            <div class="ux-list-tools"><div class="ux-view-toggle" role="group" aria-label="Режим отображения"><button class:active={orderMode==='table'} onclick={()=>orderMode='table'}>☷ Таблица</button><button class:active={orderMode==='status'} onclick={()=>orderMode='status'}>▦ По статусу</button></div><label>Сортировка <select bind:value={orderSort}><option value="name">Название А–Я</option><option value="price_desc">Цена ↓</option><option value="price_asc">Цена ↑</option><option value="quantity">Количество ↓</option></select></label></div>
            {#if orderMode==='table'}
              <div class="ux-table-scroll"><table class="ux-data-table"><thead><tr><th>ПРЕДМЕТ</th><th>ТИП</th><th>ШТ.</th><th>ЦЕНА</th><th>СТАТУС</th><th></th></tr></thead><tbody>
                {#each visibleOrders as o (o.id)}<tr class:selected={selectedOrder?.id===o.id} class="ux-selectable-order-row" onclick={()=>pickOrder(o)}><td><button class="ux-row-item" title={orderLabel(o)} onclick={e=>{e.stopPropagation();pickOrder(o);}}>{orderLabel(o)}</button></td><td><span class="ux-type-pill" class:ux-buy={o.type==='buy'}>{orderSide(o)}</span></td><td>{o.quantity}</td><td class="ux-price"><span class="plat-inline">{#if platinumText(o.platinum)}<img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/><span>{platinumText(o.platinum)}{o.perTrade>1?' / '+o.perTrade+' шт.':''}</span>{:else}<span>—</span>{/if}</span></td><td><span class="ux-status-pill" class:ux-muted-status={o.visible===false}>{o.visible===false?'Скрыт':'Активен'}</span></td><td><button class="ux-row-arrow" aria-label={'Показать ордер: '+orderLabel(o)} title="Показать ордер" onclick={e=>{e.stopPropagation();pickOrder(o);}}><svg aria-hidden="true" focusable="false" width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M3 13 13 3M5 3h8v8"/></svg></button></td></tr>
                {:else}<tr><td class="ux-empty-cell" colspan="6">{!state.connected?'Войди в WFM, чтобы просмотреть ордера':knownOrders?'Нет ордеров для выбранного фильтра.':'Обнови список ордеров.'}</td></tr>{/each}
              </tbody></table></div>
            {:else}
              <div class="ux-status-groups">
                {#each [{name:'Активные',hidden:false},{name:'Скрытые',hidden:true}] as group}
                  <div class="ux-status-group"><h3>{group.name} <span>{knownOrders?visibleOrders.filter(o=>(o.visible===false)===group.hidden).length:'—'}</span></h3>
                    {#each visibleOrders.filter(o=>(o.visible===false)===group.hidden) as o (o.id)}
                      <button class="ux-order-tile" class:selected={selectedOrder?.id===o.id} onclick={()=>pickOrder(o)}><span><strong title={orderLabel(o)}>{orderLabel(o)}</strong><small>{orderSide(o)} · {o.quantity} шт.</small></span><span class="ux-price"><span class="plat-inline">{#if platinumText(o.platinum)}<img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/><span>{platinumText(o.platinum)}{o.perTrade>1?' / '+o.perTrade+' шт.':''}</span>{:else}<span>—</span>{/if}</span> →</span></button>
                    {:else}<p class="ux-empty-compact">{knownOrders?'Нет ордеров':state.connected?'Обнови список ордеров.':'Войди в WFM, чтобы просмотреть ордера'}</p>{/each}
                  </div>
                {/each}
              </div>
            {/if}
          </section>
          <aside class="ux-feature-panel ux-context-panel ux-order-market-context">
            <div class="ux-section-head ux-order-compact-head"><div><h2>{selectedOrder?'':'Выбери ордер'}</h2></div></div>
            {#if selectedOrder}
              {#key selectedOrder.id}
                <div class="ux-order-panel-animate">
                  <div class="ux-order-selected"><strong title={orderLabel(selectedOrder)}>{orderLabel(selectedOrder)}</strong><span class="ux-status-pill" class:ux-muted-status={selectedOrder.visible===false}>{selectedOrder.visible===false?'Скрыт':'Активен'}</span></div>
                  <small class="order-identity">{orderSide(selectedOrder)} · {selectedOrder.quantity} шт. {ownVariant(selectedOrder)?' · '+ownVariant(selectedOrder):''}</small>
                  <div class="tenno-order-compact-market" aria-label="Три нижних цены продажи WFM">
                    <div class="tenno-compact-market-label"><span>Продают онлайн · за 1 шт.</span><a href={wfmItemUrl(selectedOrder)} target="_blank" rel="noreferrer">WFM ↗</a></div>
                    {#if orderMarketLoading}<p class="ux-empty-compact">Получаю предложения…</p>
                    {:else if orderMarket?.sell_orders?.length}
                      {#each orderMarket.sell_orders.slice(0,3) as seller,i}
                        <div class="tenno-compact-seller" title={seller.name}>
                          <span class="tenno-compact-seller-name">{i+1}. {seller.name}</span>
                          <span class="tenno-compact-seller-stock">{seller.quantity} шт.</span>
                          <strong><img src={platinumIcon} alt=""/>{seller.unit_price}</strong>
                        </div>
                      {/each}
                    {:else}<p class="ux-empty-compact">{orderMarketError||'Нет предложений онлайн'}</p>{/if}
                  </div>
                  <div class="tenno-order-compact-edit">
                    <label>{lotLabel(selectedOrder)}<input type="number" min="1" disabled={!!busy} bind:value={platinum} oninput={()=>{confirmed='';}}/></label>
                    <label>Количество<input type="number" min="1" disabled={!!busy} bind:value={quantity} oninput={()=>{confirmed='';}}/></label>
                  </div>
                  <div class="order-prices">
                    <button class="ux-gold-button tenno-compact-update" onclick={()=>orderAction('update')} disabled={!!staleOrdersWarning||!!busy||!overviewOrderSaveReady}>Сохранить</button>
                    <button class="reprice" onclick={()=>orderAction('reprice')} disabled={!!staleOrdersWarning||!!busy} title="Сравнить текущий ордер с рынком и историей за 7 дней">Переоценка</button>
                  </div>
                  <div class="order-tools">
                    <button onclick={()=>orderAction('visibility')} disabled={!!staleOrdersWarning||!!busy}>{selectedOrder.visible===false?'Вернуть на рынок':'Скрыть'}</button>
                    <button onclick={()=>orderAction('close')} disabled={!!staleOrdersWarning||!!busy||!Number.isInteger(quantity)||quantity<1||quantity>selectedOrder.quantity||quantity%(selectedOrder.perTrade||1)!==0}>
                      {quantity===selectedOrder.quantity?'Закрыть весь ордер':'Закрыть '+(quantity||0)+' шт.'}
                    </button>
                    <button class="danger" onclick={()=>orderAction('delete')} disabled={!!staleOrdersWarning||!!busy}>Удалить</button>
                  </div>
                  <small class="order-explain">Для частичного обмена введи количество. Удаление не записывает сделку.</small>
                </div>
              {/key}
                {:else}<div class="ux-context-empty"><div class="ux-empty-emblem">⇄</div><h3>Выбери ордер</h3><p>Выбери строку, чтобы увидеть цены продавцов и изменить ордер.</p><span>{knownOrders?orderSummary(orders.length,true):state.connected?'Обнови список ордеров.':'Войди в WFM, чтобы просмотреть ордера'}</span></div>{/if}
          </aside>
        </div>
        <label class="ux-auto-setting"><input type="checkbox" checked={state.auto} onchange={autoSwitch}/> Предлагать закрытие после обмена <span>Проверяй количество перед подтверждением на WFM.</span></label>
        {/if}
      </div>
    {:else if page==='Аналитика'}
      <div class="ux-page" aria-label="Аналитика инвентаря и торговых операций">
        {#if route==='valuation'}
          <div class="ux-mini-stats tenno-inventory-valuation-stats">
            <div><span>ПРЕДМЕТОВ</span><strong>{metrics.priced===null?'—':inventoryStats.totalItems}</strong></div>
            <div><span>С ЦЕНОЙ WFM</span><strong>{metrics.priced ?? '—'}</strong></div>
            <div><span>ВНЕ ОЦЕНКИ</span><strong>{metrics.priced===null?'—':inventoryStats.unpricedItems}</strong></div>
            <div><span>ПО ЦЕНАМ ПРОДАВЦОВ</span><strong><span class="plat-inline"><img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt=""/>{metrics.value?.toLocaleString('ru-RU') ?? '—'}</span></strong></div>
          </div>
          <div class="tt-valuation-spread">
            <section class="tt-reading-panel tenno-inventory-valuation">
              <h2>Стоимость инвентаря</h2>
              {#await import('./ArchiveValuation.svelte')}
                <p role="status">Загружаю…</p>
              {:then screen}
                <screen.default stats={inventoryStats} value={metrics.value}/>
              {:catch}
                <p role="alert">Не удалось загрузить раздел. Перезапусти приложение.</p>
              {/await}
              <p class="ux-analytics-note">
                {#if inventoryStats.coverage!=null}
                  Покрытие ценами WFM — {inventoryStats.pricedItems} из {inventoryStats.totalItems} ({inventoryStats.coverage.toLocaleString('ru-RU')} %).
                  {#if inventoryStats.pricedItems}
                    За последние {inventoryStats.freshMinutes} мин — {inventoryStats.freshItems}, старше — {inventoryStats.staleItems}.
                    Последняя цена — {new Date(inventoryStats.newestPrice*1000).toLocaleString('ru-RU')}.
                  {/if}
                {/if}
                Это стоимость запасов по ценам продавцов, не сумма, за которую их можно продать сейчас.
                {#if inventoryStats.referenceItems}Только справочная цена: {inventoryStats.referenceItems} поз. В сумму не входят.{/if}
              </p>
            </section>
            <section class="tt-reading-panel tt-ranked">
              <header><h2>Самые ценные позиции</h2><button class="tt-action-link" onclick={()=>choosePage('items')}>В инвентарь →</button></header>
              <div class="table-scroll"><table><thead><tr><th>Предмет</th><th>Кол-во</th><th>Цена</th><th>Всего</th></tr></thead>
                <tbody>{#each inventoryStats.top as item}
                  <tr><td><button class="tt-action-link" title="Открыть вариант и цену продажи" onclick={()=>valuationItem(item)}>{item.name}{item.rank!=null?' · ранг '+item.rank:''}{item.charges!=null?' · заряды '+item.charges:''} →</button></td><td>{item.quantity}</td><td>{item.price.toLocaleString('ru-RU')} пл.</td><td>{item.value.toLocaleString('ru-RU')} пл.</td></tr>
                {:else}<tr><td colspan="4">Пока нет позиций с проверенной ценой WFM.</td></tr>{/each}</tbody>
              </table></div>
              {#key demandRevision+':'+inventoryRevision+':'+state.username+':'+state.connected}
                <InventoryLiquidity {clockNow} connected={state.connected} onOpen={openDemand}/>
              {/key}
            </section>
          </div>
        {:else}
        <div class="ux-actionbar ux-analytics-toolbar"><label class="ux-period">Период <select bind:value={period} onchange={fetchStats}><option value="1d">За день</option><option value="7d">7 дней</option><option value="30d">30 дней</option><option value="all">Всё время</option></select></label><button class="ux-gold-button" onclick={fetchStats} disabled={!!busy}>↻ Обновить историю</button><button onclick={marketStats} disabled={!!busy}>Изучить 10 предметов рынка</button><span class="ux-analytics-note">Только подтверждённые игровые обмены</span></div>
        {#snippet journalAmount(value)}
          {#if Number.isFinite(value)}
            <span class="plat-inline plat-inline-compact tt-journal-amount"><img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="пл."/>{value.toLocaleString('ru-RU')}</span>
          {:else}—{/if}
        {/snippet}
        <div class="ux-mini-stats ux-analytics-stats">
          <div>{@render engraving('M4 5v14h16M8 13l4-4 3 3 6-7M16 5h5v5')}<span>ВЫРУЧКА</span><strong>{@render journalAmount(report?.revenue)}</strong><small>Продаж за период · {report?.sales_count??'—'}</small></div>
          <div>{@render engraving('M4 5v14h16M8 7l4 4 3-3 6 7m-5 0h5v-5')}<span>РАСХОДЫ</span><strong>{@render journalAmount(report?.expenses)}</strong><small>Покупок за период · {report?.purchases_count??'—'}</small></div>
          <div class:loss={report?.cash_flow<0}>{@render engraving('M2 8h18l-5-5M22 16H4l5 5')}<span>ДЕНЕЖНЫЙ ПОТОК</span><strong>{@render journalAmount(report?.cash_flow)}</strong><small>Выручка за вычетом расходов</small></div>
          <div class:loss={report?.realized_profit<0}>{@render engraving('M12 2l9 8-9 12-9-12ZM3 10h18M8 10l4-8 4 8-4 12Z')}<span>РЕАЛИЗОВАННАЯ ПРИБЫЛЬ</span><strong>{@render journalAmount(report?.realized_profit)}</strong><small>Учтено продаж · {report?.known_sales??'—'} из {report?.sales_count??'—'}</small></div>
        </div>
        <div class="ux-dual-layout ux-analytics-layout">
          <section class="ux-feature-panel ux-list-panel"><div class="ux-section-head"><div><span class="ux-heading-symbol">▥</span><h2>Финансовый журнал</h2></div><span class="ux-head-hint">{period==='all'?'За всё время':'Выбранный период'}</span></div>
            <div class="ux-tabs" role="group" aria-label="Разделы аналитики">{#each [['summary','Сводка'],['sales','Продажи'],['purchases','Покупки'],['profit','Прибыль']] as mode (mode[0])}<button class:active={analyticsMode===mode[0]} aria-pressed={analyticsMode===mode[0]} onclick={()=>analyticsMode=mode[0]}>{mode[1]}</button>{/each}</div>
            {#if analyticsMode==='summary'}
              <div class="ux-summary-grid">
                <div class="ux-summary-card">
                  <span>СРЕДНЯЯ ЦЕНА ПРОДАЖИ</span><strong>{@render journalAmount(report?.average_sell_price)}</strong>
                  <small>За штуку · Позиций в отчёте {report?.sales?.length??'—'}</small>
                  <button class="ux-text-link" onclick={()=>analyticsMode='sales'}>Все продажи →</button>
                </div>
                <div class="ux-summary-card">
                  <span>СРЕДНЯЯ ЦЕНА ПОКУПКИ</span><strong>{@render journalAmount(report?.average_buy_price)}</strong>
                  <small>За штуку · Позиций в отчёте {report?.purchases?.length??'—'}</small>
                  <button class="ux-text-link" onclick={()=>analyticsMode='purchases'}>Все покупки →</button>
                </div>
              </div>
              <div class="ux-analysis-callout">
                <strong>Себестоимость проданных предметов · {@render journalAmount(report?.cost_of_sales)}</strong>
                <p>В прибыль входят только продажи с известной себестоимостью.{#if report?.unknown_sales} Продаж без расчёта · {report.unknown_sales}. Они учтены в выручке.{/if}</p>
                <button onclick={()=>analyticsMode='profit'}>Прибыль по предметам →</button>
              </div>
              <div class="ux-summary-recent"><h3>Последние подтверждённые игровые обмены</h3>
                <small>{state.connected?'Профиль WFM':'Локальный архив без входа'} · {historyTotal}</small>
                {#if historyTotal>4}
                  <nav aria-label="Страницы обменов">
                    <button disabled={!!busy || !historyOffset} onclick={()=>fetchStats(historyOffset-4,true)}>← Новее</button>
                    {historyOffset+1}–{historyOffset+history.length}
                    <button disabled={!!busy || historyOffset+4>=historyTotal} onclick={()=>fetchStats(historyOffset+4,true)}>Старше →</button>
                  </nav>
                {/if}
                {#each recentConfirmedTrades as entry}
                  <div><span>{entry.when||'—'}</span><strong>{entry.direction==='sell'?'Продажа · ':entry.direction==='buy'?'Покупка · ':'Обмен без классификации · '}{entry.name||'Предмет'}</strong><span>{#if ['sell','buy'].includes(entry.direction)&&platinumText(entry.price)}<span class="plat-inline plat-inline-compact"><img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/><span>{platinumText(entry.price)}</span></span>{:else}—{/if}</span></div>
                {:else}<p class="ux-empty-compact">Нет записанных подтверждённых игровых обменов за выбранный период. Торговые обращения и закрытия ордеров здесь не отображаются.</p>{/each}</div>
              <div class="ux-finance-diagnostics" aria-live="polite">
                <span>Учтено продаж: <b>{report?.sales_count??0}</b> · покупок: <b>{report?.purchases_count??0}</b></span>
                <span>Обращений WFM: <b>{report?.inquiries_count??0}</b> · изменений ордеров: <b>{report?.changed_orders_count??0}</b> (не продажи)</span>
                {#if (report?.other??0)>0||(report?.incomplete_trades??0)>0}<span class="ux-warning">Неразобранных обменов: {report?.other??0}; без корректной суммы: {report?.incomplete_trades??0}. Они не учитываются в финансах.</span>{/if}
                <small>Подтверждение берётся из EE.log. Обмены, совершённые до начала отслеживания, автоматически не импортируются.</small>
                <button onclick={copyFinanceDiagnostics}>Скопировать диагностику учёта</button>
              </div>
            {:else}
              {@const profitView=analyticsMode==='profit'}
              {@const buying=analyticsMode==='purchases'}
              {#if profitView}
                <div class="ux-profit-view">
                  <div><span>СЕБЕСТОИМОСТЬ ПРОДАЖ</span><strong>{@render journalAmount(report?.cost_of_sales)}</strong><p>Затраты на проданные предметы, включая покупки до начала периода.</p></div>
                  <div class:loss={report?.realized_profit<0}>{@render engraving('M12 2l9 8-9 12-9-12ZM3 10h18M8 10l4-8 4 8-4 12Z')}<span>РЕАЛИЗОВАННАЯ ПРИБЫЛЬ</span><strong>{@render journalAmount(report?.realized_profit)}</strong><p>Выручка за вычетом себестоимости только по учтённым продажам.</p></div>
                </div>
                <p class="ux-explanation">В таблице показано, сколько продаж вошло в расчёт по каждому предмету. Без расчёта · {report?.unknown_sales??'—'}. Неизвестная себестоимость отмечена прочерком.</p>
              {:else}
                <div class="ux-analysis-callout">
                  <strong>{buying?'Средняя цена покупки':'Средняя цена продажи'} за штуку · {@render journalAmount(buying?report?.average_buy_price:report?.average_sell_price)}</strong>
                  <p>Среднюю цену считаем по количеству штук в сделках с одним видом предмета. Обмены без точного количества и цены за штуку входят только в итоговую сумму.</p>
                </div>
              {/if}
              <div class="ux-table-scroll">
                <table class="ux-data-table tt-journal-table">
                  <thead><tr>
                    <th>Предмет</th>
                    {#if profitView}<th>Учтено</th><th>Себестоимость</th><th>Прибыль</th>
                    {:else}<th>Кол-во</th><th>Средняя за шт.</th><th>Итого</th>{/if}
                  </tr></thead>
                  <tbody>
                    {#each (buying?report?.purchases:report?.sales)??[] as entry (entry.name)}
                      <tr>
                        <td>{entry.name}</td>
                        {#if profitView}
                          <td>{entry.known_sales??'—'} из {entry.count}</td>
                          <td>{@render journalAmount(entry.cost_of_sales)}</td>
                          <td class="ux-price">{@render journalAmount(entry.realized_profit)}</td>
                        {:else}
                          <td>{entry.qty||'—'}</td>
                          <td>{@render journalAmount(entry.average_price)}</td>
                          <td class="ux-price">{@render journalAmount(entry.total)}</td>
                        {/if}
                      </tr>
                    {:else}
                      <tr><td class="ux-empty-cell" colspan="4">Пока нет подтверждённых {buying?'покупок':'продаж'} за выбранный период.</td></tr>
                    {/each}
                  </tbody>
                </table>
              </div>
              {#if profitView}<button class="ux-gold-button" onclick={()=>costExpanded=true}>Добавить себестоимость →</button>{/if}
            {/if}
          </section>
          <aside class="ux-feature-panel ux-context-panel ux-cost-panel"><div class="ux-section-head"><div><span class="ux-heading-symbol">✧</span><h2>Себестоимость</h2></div></div>
            <div class="ux-cost-copy"><span class="ux-cost-emblem">{@render engraving('M12 2v19M5 21h14M3 6h18M6 6l-4 9h8ZM18 6l-4 9h8ZM2 15q4 5 8 0M14 15q4 5 8 0')}</span><strong>Стоимость по покупкам</strong><p>Сначала списываем самые ранние покупки из журнала. Учитываем покупку того же предмета и ранга до продажи.</p></div>
            {#if costExpanded}
              <div class="ux-detail-body">
                <label class="ux-input-line">Название как в журнале<input placeholder="Укажи ранг, если он есть" bind:value={basisName}/></label>
                <label class="ux-input-line">Себестоимость, пл. за шт.<input type="number" min="0" max="900000" step="any" placeholder="Не указана" bind:value={basisValue}/></label>
                <button class="ux-gold-button ux-full" onclick={saveCost} disabled={!!busy||!basisName.trim()||!Number.isFinite(basisValue)||basisValue<0||basisValue>900000}>Сохранить себестоимость</button>
                <button class="ux-full" onclick={()=>costExpanded=false}>Свернуть</button>
              </div>
            {:else}<button class="ux-gold-button ux-full" onclick={()=>costExpanded=true}>+ Добавить себестоимость</button>{/if}
            <p class="ux-explanation">Ручная цена сохраняется локально и имеет приоритет перед ценой покупки в журнале. Укажи 0 только для бесплатного предмета.</p>
          </aside>
        </div>
        <section class="ux-feature-panel ux-market-panel"><div class="ux-section-head"><div><span class="ux-heading-symbol">◈</span><h2>Рынок WFM · последние 7 дней</h2></div><span class="ux-head-hint">{scope||'Выборка из 10 предметов'}</span></div>
          <p class="ux-explanation">Рыночные оценки WFM и прогнозы не входят в доходы, расходы и прибыль журнала.</p>
          <div class="ux-tabs" role="group" aria-label="Режим рыночной статистики"><button class:active={marketMode==='top'} onclick={()=>marketMode='top'}>Список предметов</button><button class:active={marketMode==='volume'} onclick={()=>marketMode='volume'}>По объёму</button></div>
          {#if market.length}
            <div class="ux-market-grid">
              {#each (marketMode==='volume'?[...market].sort((a,b)=>Number(b.volume||0)-Number(a.volume||0)):market) as row}
                <div class="ux-market-item">
                  <strong>{row.name}</strong>
                  <span>Медиана <b>{@render journalAmount(row.median)}</b></span>
                  <span>Закрытых ордеров <b>{fmt(row.volume)}</b></span>
                  <span>Расчётный оборот <b>{@render journalAmount(row.turnover)}</b></span>
                </div>
              {/each}
            </div>
          {:else}<div class="ux-market-empty"><span>◇</span><strong>Рыночная выборка не загружена</strong><p>Изучи 10 предметов, чтобы увидеть медиану, объём закрытых объявлений и расчётный оборот. Это не подтверждённые сделки.</p><button class="ux-gold-button" onclick={marketStats} disabled={!!busy}>Изучить рынок</button></div>{/if}
        </section>
        {/if}
      </div>
    {:else if route==='loot'}
      {#await import('./features/sessions-events/LootJournal.svelte')}
        <p role="status">Загружаю журнал добычи…</p>
      {:then screen}
        <screen.default {clockNow} onSessions={()=>choosePage('sessions')}/>
      {:catch}
        <p role="alert">Не удалось открыть журнал добычи. Перезапусти приложение.</p>
      {/await}
    {:else if route==='sessions'}
      {#await import('./features/sessions-events/SessionsScreen.svelte')}
        <p role="status">Загружаю сессии…</p>
      {:then screen}
        <screen.default {clockNow} {world} {gameSettings}/>
      {:catch}
        <p role="alert">Не удалось открыть сессии и события. Перезапусти приложение.</p>
      {/await}
    {:else if route==='routes'}
      {#await import('./features/farm-routes/FarmScreen.svelte')}
        <p role="status">Загружаю маршруты…</p>
      {:then screen}
        <screen.default {inventoryRevision} world={farmWorld} initialId={buildFarmId} initialMethod={goalLink?.mode ?? ''}
          craftQuantity={goalLink?.craft ? goalLink.quantity : null} onback={goalLink?.craft ? returnToCraft : null}/>
      {:catch}
        <p role="alert">Не удалось открыть маршруты фарма. Перезапусти приложение.</p>
      {/await}
    {:else if route==='builds'}
      {#await import('./features/build-completeness/BuildScreen.svelte')}
        <p role="status">Загружаю билды…</p>
      {:then screen}
        <screen.default {inventoryRevision} onreserved={reservesChanged} onfarm={openBuildFarm} initialBuild={goalLink?.id ?? ''}/>
      {:catch}
        <p role="alert">Не удалось открыть раздел «Билды». Перезапусти приложение.</p>
      {/await}
    {:else if route==='collection'||route==='relics'}
      {#key route + ':' + inventoryRevision}
        {#await import('./features/PlanningScreen.svelte')}
          <p role="status">Загружаю планировщик…</p>
        {:then screen}
          <screen.default collection={route==='collection'} initialTarget={goalLink?.route==='collection' ? goalLink : null} onreserved={reservesChanged} onfarm={openCraftFarm}/>
        {:catch}
          <p role="alert">Не удалось открыть планировщик. Перезапусти приложение.</p>
        {/await}
      {/key}
      {#if route==='relics'}
        <details class="tt-relic-page relic-ocr-fold" open={relicMatches.length > 0 || relicPending || manualPending}>
          <summary>Распознавание наград (OCR) <small>{relicPending?'Распознаю…':relicMatches.length?'Наград: '+relicMatches.length:'Сканирование · '+ocrKey}</small></summary>
          <section class="tt-scanner"><header class="tt-section-row"><div><h2>{@render engraving('M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6M1 12h22M8 9l4-4 4 4m0 6-4 4-4-4')}Распознавание наград реликвий</h2><small>Снимок активного окна Warframe · {ocrKey}</small></div><button class="tt-action-link" onclick={()=>{choosePage('items');category='relics';}}>Мои реликвии →</button></header>
            <div class="toolbar tt-scan-actions"><button class="primary" onclick={scanRelic} disabled={manualPending} title="В активном Warframe: {ocrKey}">{manualPending?'Переключись в Warframe…':'Сканировать экран'}</button><button onclick={()=>choosePage('ocr')}>Настройки OCR</button><small class="muted" aria-live="polite">{relicAutoError || (relicPending?'Распознаю награды…':relicAuto?({waiting_catalog:'Ожидание каталога WFM',starting:'Подключаюсь к Warframe…',waiting_game:'Ожидание активного окна Warframe',watching:'Слежение за наградами активно',log_signal:'Сигнал наград обнаружен · OCR'}[relicAutoStage]||'Авто OCR включён'):'Авто OCR выключен')}</small></div>
            <div class="relic-grid" aria-live="polite">{#each relicMatches as reward,i}
              <div class="reward relic-price-card" class:best={i===bestReward}>
                <small>НАГРАДА {i+1}{#if i===bestReward}<em title="Наибольшая цена продажи среди свежих предложений WFM">Лучшая цена</em>{/if}</small>
                <strong>{#if runeArt(reward)}<img width="21" height="21" style="vertical-align:middle" src={runeArt(reward)} alt=""/> {/if}{reward?.name||reward?.problem||'Не распознано'}</strong>
                <div class="relic-price-main">
                  <span>Продажа от</span>
                  <b><span class="plat-inline">{#if platinumText(reward?.market?.sell)}<img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/><span>{platinumText(reward?.market?.sell)}</span>{:else}<span>—</span>{/if}</span></b>
                </div>
                <div class="relic-price-extra"><span>Покупают за</span><b><span class="plat-inline">{#if platinumText(reward?.market?.buy)}<img class="tenno-currency-icon tenno-currency-icon-platinum" src={platinumIcon} alt="" aria-hidden="true"/><span>{platinumText(reward?.market?.buy)}</span>{:else}<span>—</span>{/if}</span></b></div>
                <div class="relic-price-extra"><span>Дукаты</span><b><span class="plat-inline">{#if reward?.ducats!=null}<img class="tenno-currency-icon" src={ducatIcon} alt=""/>{reward.ducats}{:else}—{/if}</span></b></div>
                <p class="relic-price-status">{reward?.problem||(reward?.market?.status==='unavailable'?'Цена WFM недоступна':reward?.market?.status==='fresh'?(reward.market.sell==null?'Нет доступных продавцов':'Цена из кэша WFM · свежая'):reward?.market?.status==='stale'?'Сохранённая цена · обновляется':reward?.slug?'Цена загружается в фоне':'Ожидание OCR')}</p>
              </div>{:else}<p class="tt-ocr-empty">После сканирования здесь появятся награды и цены.</p>{/each}</div>
          </section>
        </details>
      {/if}
    {:else if page==='База предметов'}
      {#await import('./ItemDatabase.svelte')}
        <p role="status">Загружаю…</p>
      {:then screen}
        <screen.default/>
      {:catch}
        <p role="alert">Не удалось загрузить раздел. Перезапусти приложение.</p>
      {/await}
    {:else if page==='Реликвии и события'}
      <div class="tt-relic-page">
      <header class="tt-section-row tt-world-header"><h2>Мировые события</h2><p class="muted" class:cycle-warning={!!(worldError||worldStatus(world,clockNow))} aria-live="polite">{worldError||worldStatus(world,clockNow)|| (worldRefreshing?'Обновляем мировые события…':'Данные обновляются автоматически каждые 60 секунд')}</p><button onclick={()=>fetchWorld()} disabled={worldRefreshing}>Обновить события</button></header>
      <div class="two-col tt-world-panels"><section class="panel"><div class="panelhead"><h2>Циклы и события</h2></div>
        {#each overviewCycles as e (e.key)}
          <div class="statusline world-cycle-line"><span><img src={e.icon} alt="" width="31" height="31" loading="lazy"/>{e.name}</span><strong>{e.available?e.state:'Нет свежих данных'}</strong><time>{e.available?cycleRemaining(e.expiry):'—'}</time></div>
        {/each}
        {#each extraWorldCycles as e (e.key)}
          <div class="statusline world-cycle-line"><span>{e.name}</span><strong>{isFreshCycle(e,clockNow)?e.state:'Нет свежих данных'}</strong><time>{isFreshCycle(e,clockNow)?cycleRemaining(e.expiry):'—'}</time></div>
        {/each}
      </section><section class="panel"><div class="panelhead"><h2>Разломы Бездны</h2></div><div class="table-scroll fissures"><table><thead><tr><th>УРОВЕНЬ</th><th>МИССИЯ</th><th>МЕСТО</th><th>ДО КОНЦА</th></tr></thead><tbody>
        {#each freshFissures as e (e.identity)}
          {@const accent=fissureAccent(e)}
          <tr data-tier={accent}>
            <td class="fissure-tier-cell">
              <div class="fissure-id">
                {#if fissureArt(e)}<img src={fissureArt(e)} width="28" height="28" alt=""/>{/if}
                <div><span class="fissure-tier">{accent==='omnia'?'Омния':accent==='requiem'?'Реквием':e.tier||e.name||'—'}</span><span class="fissure-mode" class:fissure-steel={e.is_hard===true} class:fissure-mode-unknown={e.is_hard==null} title={fissureMode(e.is_hard)}>{fissureMode(e.is_hard)}</span></div>
              </div>
            </td><td>{e.mission||e.state||'—'}</td><td>{e.node||'—'}</td><td>{cycleRemaining(e.expiry)}</td></tr>
        {:else}<tr><td colspan="4" class="empty">Нет подтверждённых свежих данных о разломах</td></tr>{/each}
      </tbody></table></div></section></div>
      </div>
    {:else if page==='Настройки'}
      <div class="tt-settings">
        {#if route==='ocr'}
          <section class="tt-reading-panel">
            <h2>Распознавание наград реликвий</h2>
            <div class="toolbar tt-scan-actions">
              <button class="primary" onclick={toggleRelic} disabled={!!busy}>{relicAuto?'Отключить авто OCR':'Включить авто OCR в игре'}</button>
              <small class="muted" aria-live="polite">{relicAutoError || (savedRelicRoi===null?'Проверяем настройки…':relicAuto?'Автосканирование включено':'Автосканирование выключено')}</small>
            </div>
            {#if gameSettings}
              <h2>События Warframe · EE.log</h2>
              <div class="toolbar" style="flex-wrap:wrap">
                {#each [['missions','История миссий'],['advice','Советы по реликвиям']] as option}
                  <button disabled={gameSaving} aria-pressed={gameSettings[option[0]]} class:primary={gameSettings[option[0]]}
                    onclick={()=>configureGame({[option[0]]:!gameSettings[option[0]]})}>{option[1]} · {gameSettings[option[0]]?'вкл':'выкл'}</button>
                {/each}
                <small>Авто-OCR Разлома и перекрутов недоступен до проверки реальных игровых кадров. Ручной PNG и текст доступны в разделе модов Разлома.</small>
              </div>
              <div class="toolbar"><button onclick={()=>configureGame({},true)} disabled={gameSaving}>
                {gameSettings.linked?'Отключить автоимпорт':'Подключить JSON'}</button>
                <small class="muted">После входа, миссии или обмена принимаем только более свежий снимок из выбранного файла. До выхода или ручной синхронизации.</small>
              </div>
            {/if}
            {#await import('./RelicRoiSettings.svelte')}
              <p role="status">Загружаю режим распознавания…</p>
            {:then screen}
              <screen.default saved={savedRelicRoi} onsave={saveRoi}/>
            {:catch}
              <p role="alert">Не удалось открыть настройки области OCR.</p>
            {/await}
            <button class="tt-action-link" onclick={()=>choosePage('relics')}>К реликвиям →</button>
          </section>
        {:else if route==='signal'}
          <section class="tt-pref-hero"><div><h2>Торговые уведомления</h2><p>Баннер и короткий звук при входящем сообщении Warframe Market.</p><button class="primary" onclick={sound}>Проверить уведомление и звук</button></div>
            <svg class="tt-bell-art" viewBox="0 0 460 216" aria-hidden="true" focusable="false" fill="none"><g stroke="currentColor" stroke-width=".7" opacity=".38"><path d="M0 108h144m170 0h146M230-22v58m0 143v58M68 108h45l17-17h11m179 34h24l17-17h99"/><circle cx="230" cy="108" r="91" stroke-dasharray="1 8"/><circle cx="230" cy="108" r="77"/><circle cx="230" cy="108" r="70" stroke-dasharray="48 8 2 8"/><path d="m230 12 96 96-96 96-96-96z" stroke-dasharray="24 13"/><path d="m230 26 5 5-5 5-5-5z m77 77 5 5-5 5-5-5z m-154 0 5 5-5 5-5-5z m77 77 5 5-5 5-5-5z"/></g><g stroke="currentColor" stroke-linejoin="round"><path d="M200 135q11-10 12-29l1-17q1-12 17-17 16 5 17 17l1 17q1 19 12 29l-30 6z" fill="#292d2c" stroke-width="1.7"/><path d="M195 139q12-1 35 6 23-7 35-6l-5-4-30 6-30-6z" fill="#a18c65" fill-opacity=".36"/><path d="M222 144q3 10 8 12 5-2 8-12m-12-73v-7l4-7 4 7v7m-17 16q13-8 26 0m-29 10q8-1 16-6 8 5 16 6m-30 5-2 17m6-10 10-7 10 7-10 15z"/><path d="M194 92q-15 17-7 36m79-36q15 17 7 36 M187 86q-21 22-10 48m96-48q21 22 10 48" opacity=".55"/></g></svg>
          </section>
          <section class="tt-reading-panel"><h2>Горячие клавиши</h2>
            <HotkeySettings rows={shortcutRows} {showWorldOverlay} onOcr={key=>ocrKey=key}/>
          </section>
        {:else if route==='trade-settings'}
          <section class="tt-trade-settings"><header><h2>{@render engraving('M12 2l9 4-1 9-8 7-8-7-1-9ZM8 12l3 3 5-6')}Торговля и безопасность</h2><span class:linked={state.connected}>{wfmLoginLabel}</span></header>
            <div class="tt-pref-row"><span class="pref-seal">{@render engraving('M2 12Q12 -3 22 12Q12 27 2 12ZM16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0')}</span><div><label for="market-status">Статус на Warframe Market</label><p>Видимость для других участников рынка.</p></div>
              <select id="market-status" value={marketStatus} onchange={e=>setMarketStatus(e.currentTarget.value)}><option value="unknown">Неизвестен</option><option value="ingame">В игре</option><option value="online">Онлайн</option><option value="invisible">Невидимый</option></select></div>
            <div class="tt-pref-row"><span class="pref-seal">{@render engraving('M3 8h16l-5-5M21 16H5l5 5M8 12l3 3 5-6')}</span><div><label for="archive-trade-auto">Предлагать закрытие после обмена</label><p>При точном совпадении приложение подставит количество и запросит подтверждение. После перезапуска функция выключена.</p></div>
              <label class="tt-toggle" for="archive-trade-auto"><input id="archive-trade-auto" type="checkbox" checked={state.auto} onchange={autoSwitch}/><span>{state.auto?'Включён':'Выключен'}</span></label></div>
            <div class="tt-pref-row"><span class="pref-seal">{@render engraving('M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 20a8 6 0 0 1 16 0ZM12 1v2')}</span><div><strong>Сессия WFM</strong><p>{state.connected?(state.username||'WFM')+' · Подключено':'Отключено'}</p></div><button disabled={!state.connected} onclick={logout}>Завершить WFM-сессию</button></div>
            <p class="muted">Если WFM вернёт ошибку, повторная отправка ордера потребует ручного действия.</p>
          </section>
        {:else}
          <div class="tt-diagnostic-grid"><section class="tt-reading-panel"><h2>Журнал Warframe</h2>
            <dl><div><dt>EE.log</dt><dd>{health.exists?'Подключен':'Недоступен'}</dd></div><div><dt>Найдено WFM-меток</dt><dd>{health.wfm||0}</dd></div><div><dt>Распознано входящих WFM</dt><dd>{health.incoming||0}</dd></div></dl><code>{health.file||'Путь определится при запуске'}</code>
            <p>Если оба счётчика равны нулю, EE.log не передал сообщение приложению. Если растут только метки, формат сообщения не распознан.</p></section>
            <section class="tt-reading-panel"><h2>Диагностика мировых событий</h2><p>Запросы циклов и разломов, ответы сервера и ошибки Python. Токены WFM, cookies и ответы API целиком не сохраняются.</p><code>%LOCALAPPDATA%\TennoTrade\logs\worldstate.txt</code>
              <div class="tt-diagnostic-actions"><button disabled={diagnosticsBusy} onclick={()=>diagnosticsAction('copy')}>Скопировать лог</button><button disabled={diagnosticsBusy} onclick={()=>diagnosticsAction('save')}>Сохранить TXT</button><button disabled={diagnosticsBusy} onclick={()=>diagnosticsAction('open')}>Открыть папку с логом</button></div>
              <p>TXT в UTF-8 включает текущий журнал и архивы .1 и .2, когда файл превысил 2 МБ.</p>
            </section></div>
          <section class="tt-reading-panel"><h2>События текущего запуска</h2><div class="events">{#each feed.slice(0,20) as ev}<div class:error={ev.error}><span>{ev.when}</span>{ev.message}</div>{:else}<p>Нет событий</p>{/each}</div></section>
        {/if}
      </div>
    {/if}
    <dialog class="order-review" aria-label="Подтверждение операции WFM" bind:this={orderDialog}
      oncancel={e=>{e.preventDefault();cancelOrder();}}>
      {#if confirmedOrder}
        {@const advice=confirmedOrder.advice}
        {#if advice}
          {@const selling=advice.side==='sell'}
          {@const lots=advice.quantity/advice.per_trade}
          <h2>Переоценка ордера</h2>
          <section class="reprice-review">
            <small>Цена за {advice.per_trade} шт. · {selling?'Продажа':'Покупка'}</small>
            <strong>{advice.old_price} → {advice.proposed_price??advice.old_price} пл.</strong>
            {#if advice.threshold!=null}
              <span>{selling?'Нижний порог':'Предел покупки'} · {advice.threshold} пл.</span>
            {/if}
            {#if advice.median!=null && advice.liquidity!=null}
              <small>За 7 дней · медиана {advice.median.toLocaleString('ru-RU')} пл./шт. · объём {advice.liquidity.toLocaleString('ru-RU')} шт./день за {advice.coverage} дн. с данными</small>
            {/if}
            <span>{advice.reason}</span>
            {#if advice.eligible}
              <b>Прогноз при полном исполнении · {selling?'выручка':'расход'} {(advice.expected*lots).toLocaleString('ru-RU')} пл.</b>
              {#if selling && advice.expected_profit!=null}
                <small>Прогноз прибыли по ручной себестоимости · {(advice.expected_profit*lots).toLocaleString('ru-RU')} пл.</small>
              {/if}
            {/if}
          </section>
        {:else}
          <h2>Проверь операцию на WFM</h2>
        {/if}
        <p>{confirmedOrder.summary}</p>
        <div><a href={confirmedOrder.url} target="_blank" rel="noopener noreferrer">Открыть WFM ↗</a>
          <button onclick={cancelOrder}>{confirmedOrder.ticket?'Отмена':'Закрыть'}</button>
          {#if confirmedOrder.ticket}
          <button class="ux-gold-button" disabled={!!busy||!!staleOrdersWarning} onclick={()=>orderAction(confirmed)}>
            {confirmed==='reprice'?'Подтвердить цену':confirmed==='delete'?'Подтвердить удаление':confirmed==='close'?'Подтвердить обмен':'Подтвердить изменение'}
          </button>
          {/if}
        </div>
      {/if}
    </dialog>
    <footer>Интеграция с WFM: действия с ордерами проверяются сервером · Объём закрытых ордеров ≠ подтверждённые сделки · История сохраняется локально</footer>
  </main>
</div>
{#if stockToast}
  <div class="tenno-stock-toast" role="status" aria-live="polite">
    <span class="tenno-stock-toast-symbol" aria-hidden="true">◇</span>
    <div class="tenno-stock-toast-copy">
      <strong>ПРОВЕРЬ ПРЕДМЕТ В ИГРЕ</strong>
      <span>Снимок или обмениваемость могут быть устаревшими. Проверь наличие и доступность предмета перед публикацией.</span>
    </div>
    <button class="tenno-stock-toast-close" type="button" onclick={dismissStockToast} aria-label="Закрыть предупреждение">×</button>
  </div>
{/if}

<style>
  .relic-ocr-fold{margin-top:var(--tt-y,12px);border:1px solid var(--tt-bronze);border-radius:4px;background:var(--tt-panel)}
  .relic-ocr-fold>summary{padding:10px 12px;color:var(--tt-heading);font-weight:600;cursor:pointer}
  .relic-ocr-fold>summary small{margin-left:8px;color:var(--tt-muted);font-weight:400}
  .relic-ocr-fold>summary:focus-visible{outline:2px solid var(--tt-jade);outline-offset:-2px}
  .tt-journal-amount{display:inline-flex;font:inherit;color:inherit;letter-spacing:inherit;font-variant-numeric:tabular-nums}
  .tt-journal-table{min-width:0;font-variant-numeric:tabular-nums}
  .tt-journal-table :is(th,td):not(:first-child){width:1%;white-space:nowrap;text-align:right}
  .tt-journal-table td:first-child,.ux-summary-recent strong{overflow-wrap:anywhere}
  #tenno-archive .order-review{margin:auto;padding:24px;max-height:92dvh;overflow-y:auto;width:min(540px,90vw);border:1px solid var(--tt-bronze);
    border-radius:4px;background:var(--tt-major);color:var(--tt-paper);box-shadow:var(--tt-panel-shadow)}
  .order-prices{display:grid;grid-template-columns:1fr 1fr;gap:6px}
  .order-prices .reprice{color:var(--tt-gold);border:1px solid var(--tt-bronze);font-size:13px}
  .reprice-review{display:grid;gap:7px;margin-top:12px;padding:12px 15px;border-left:2px solid var(--tt-bronze);background:var(--tt-panel);font-size:14px;line-height:1.35}
  .reprice-review strong{font-size:24px;color:var(--tt-gold)}
  .reprice-review b{color:var(--tt-jade);font-weight:500}
  .reprice-review small{color:var(--tt-muted);font-size:13px}
  .order-review::backdrop{background:#020a11c9}
  .order-review h2{margin:0;font-size:23px}
  .order-review p{white-space:pre-line;overflow-wrap:anywhere;line-height:1.75;font-size:14px}
  .order-review>div,.exchange-suggestion,.order-tools{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
  .order-review a{color:var(--tt-gold);margin-right:auto;font-size:13px}
  .order-review button,.order-tools button,.exchange-suggestion button{min-height:32px;padding:6px 9px;font-size:12px}
  .exchange-suggestion{margin-bottom:10px;padding:8px 12px;color:var(--tt-paper);background:var(--tt-panel);border:1px solid var(--tt-bronze)}
  .exchange-suggestion span{margin-right:auto}
  .order-tools button{flex:1 1 auto;padding:5px 6px}
  .order-tools .danger{color:var(--tt-red)}
  .order-identity,.order-explain{color:var(--tt-muted);font-size:12px;line-height:1.4;overflow-wrap:anywhere}
  .order-identity{color:var(--tt-gold)}
  #tenno-archive .tt-orders .ux-data-table{min-width:0;width:100%}
  #tenno-archive .tt-orders .ux-data-table :is(th,td){padding-inline:6px}
  #tenno-archive .tt-orders .ux-row-item{max-width:100%;font-size:13px;overflow-wrap:anywhere}
  #tenno-archive .tt-orders .ux-order-selected strong{font:600 15px/1.3 var(--tt-ui);max-height:none;overflow-wrap:anywhere}
  #tenno-archive .tt-orders .tenno-order-compact-edit label{font-size:12px}
  #tenno-archive .tt-orders .ux-order-market-context{height:auto;max-height:none;overflow:visible}
  #tenno-archive .tt-orders .ux-order-market-context .ux-order-compact-head{display:none}
  @media(max-height:750px){
    #tenno-archive .tt-orders .ux-order-panel-animate{gap:6px}
    .order-tools button{font-size:11px}
  }
</style>
