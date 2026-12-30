/** Read-only publication readiness mirroring the Python trade guard. */
const NON_MUTATING_COMMANDS = new Set([
  'inventory', 'orders', 'price', 'prices', 'price_urgent',
  'inventory_market', 'order_market', 'stats', 'market_week',
]);

export function publishBlockReason(item,state,platinum,quantity,{busy='',busyCommand='',publishing=false}={}){
  if(!item)return 'Выбери предмет из инвентаря.';
  if(!state?.connected)return 'Для публикации войди в Warframe Market.';
  if(state.sell_block_reason)return state.sell_block_reason;
  if(!state?.verified || state?.cached_inventory)
    return 'Перед продажей синхронизируй инвентарь с игрой.';
  if(!item.slug || !item.market_id)
    return 'У предмета нет точного соответствия и ID Warframe Market. Справочная цена не разрешает публикацию.';
  if(item.publish_eligible !== true)
    return item.publish_block_reason || 'Продажа этой версии предмета не подтверждена.';
  const price=Number(platinum),stock=Number(quantity),available=Number(item.quantity);
  if(!Number.isInteger(price) || price<1 || price>900000)
    return 'Укажи целую цену от 1 до 900000 платины.';
  if(!Number.isInteger(stock) || stock<1 || stock>9999 || stock>available)
    return 'Количество должно быть целым и не превышать подтверждённый запас.';
  if(Number.isSafeInteger(item.item_reserve_limit) && stock>item.item_reserve_limit)
    return 'С учётом резервов предмета можно предложить не более '+item.item_reserve_limit+' шт.';
  if(publishing)return 'Публикация уже выполняется.';
  if(busy && !NON_MUTATING_COMMANDS.has(busyCommand))
    return 'Заверши текущую операцию: '+busy+'.';
  return '';
}

export function canPublishItem(item,state,platinum,quantity,busyState){
  return publishBlockReason(item,state,platinum,quantity,busyState)==='';
}

export function publicationPayload(item, platinum, quantity) {
  return item ? {key:item.key, platinum:Number(platinum), quantity:Number(quantity)} : null;
}

export function samePublication(previous, current) {
  return Boolean(previous && current && previous.key===current.key &&
    previous.platinum===current.platinum && previous.quantity===current.quantity);
}
