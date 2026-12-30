// IDs control navigation. Scene keys preserve the original artwork and layout hooks.
export const sections = [
  {id:'home', label:'Главная', icon:'home', tabs:[
    {id:'overview', label:'Обзор', scene:'Обзор'},
    {id:'events', label:'Игровые события', scene:'Реликвии и события', world:true}
  ]},
  {id:'inventory', label:'Инвентарь', icon:'inventory', tabs:[
    {id:'items', label:'Предметы', scene:'Инвентарь'},
    {id:'collection', label:'Коллекция и крафт', scene:'База предметов'}
  ]},
  {id:'trade', label:'Торговля', icon:'orders', scene:'Мои ордера', tabs:[
    {id:'market', label:'Рынок'}, {id:'orders', label:'Мои ордера'},
    {id:'history', label:'Цены и наблюдение'}, {id:'rivens', label:'Моды Разлома'}
  ]},
  {id:'builds', label:'Билды', icon:'builds', scene:'База предметов'},
  {id:'farm', label:'Фарм', icon:'relics', scene:'Реликвии и события', tabs:[
    {id:'relics', label:'Реликвии'}, {id:'routes', label:'Маршруты', world:true},
    {id:'sessions', label:'Сессии', world:true}, {id:'loot', label:'Добыча'}
  ]},
  {id:'analytics', label:'Аналитика', icon:'analytics', scene:'Аналитика', tabs:[
    {id:'valuation', label:'Оценка инвентаря'}, {id:'deals', label:'Мои сделки'}
    // #16: register liquidity here when its lazy screen is available.
  ]},
  {id:'catalog', label:'Справочник', icon:'catalog', scene:'База предметов'},
  {id:'goals', label:'Цели', icon:'goals', scene:'Цели'},
  {id:'settings', label:'Настройки', icon:'settings', scene:'Настройки', tabs:[
    {id:'signal', label:'Уведомления и клавиши', path:'M5 16h14l-2-3V9a5 5 0 0 0-10 0v4z M10 19a2 2 0 0 0 4 0 M12 2v2'},
    {id:'ocr', label:'OCR', path:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6M1 12h22'},
    {id:'trade-settings', label:'Торговля', path:'M3 8h15l-4-4 M21 16H6l4 4'},
    {id:'journal', label:'Диагностика', path:'M5 3.5h11l3 3v14H5z M14 3.5v4h5 M8 11h8 M8 14.5h8 M8 18h5'}
  ]}
];

export const routes = new Map(sections.flatMap(section =>
  (section.tabs ?? [section]).map(tab => [tab.id, {
    section, scene:tab.scene ?? section.scene, world:!!tab.world
  }])
));
