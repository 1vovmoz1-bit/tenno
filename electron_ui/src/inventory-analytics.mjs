// Live snapshot valuation, NOT a history of completed trades.
// Only explicit, positive unit prices from WFM/local cache are counted.
export function inventoryValuation(items){
  const rows=[],groups=new Map();
  let totalItems=0,totalUnits=0,pricedItems=0,unpricedItems=0,value=0;
  for(const item of Array.isArray(items)?items:[]){
    const qty=Number(item?.quantity);
    if(!Number.isInteger(qty)||qty<=0)continue;
    const name=String(item?.name||item?.slug||item?.game_ref||'Предмет');
    const category=String(item?.category||'other');
    const unit=Number(item?.sell);
    totalItems++;
    totalUnits+=qty;
    if(item?.sell==null||!Number.isFinite(unit)||unit<=0){unpricedItems++;continue;}
    pricedItems++;
    const estimated=qty*unit;
    value+=estimated;
    rows.push({name,quantity:qty,price:unit,value:estimated,category});
    const before=groups.get(category)||{category,value:0,items:0,units:0};
    before.value+=estimated;before.items++;before.units+=qty;groups.set(category,before);
  }
  rows.sort((a,b)=>b.value-a.value||a.name.localeCompare(b.name,'ru'));
  const byCategory=[...groups.values()].sort((a,b)=>b.value-a.value||a.category.localeCompare(b.category));
  return {totalItems,totalUnits,pricedItems,unpricedItems,
    value:Math.round(value*100)/100,top:rows.slice(0,8),byCategory};
}

// Null means the corresponding source has not established a number.
export function overviewMetrics(state, stats, orders) {
  const hasInventory=state.verified || state.cached_inventory || state.inventory_count>0;
  const known=hasInventory && stats && (state.inventory_count===0 || stats.totalItems>0);
  return {
    inventory:hasInventory ? state.inventory_count : null,
    priced:known ? stats.pricedItems : null,
    value:known && (stats.pricedItems>0 || !stats.totalItems) ? stats.value : null,
    active:state.connected && Array.isArray(orders) ? orders.filter(o=>o.visible!==false).length : null
  };
}
