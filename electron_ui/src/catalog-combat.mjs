const damageNames = {
  impact:'Удар',puncture:'Пронзание',slash:'Разрез',heat:'Огонь',cold:'Холод',electricity:'Электричество',
  toxin:'Токсин',blast:'Взрыв',radiation:'Радиация',gas:'Газ',magnetic:'Магнит',viral:'Вирус',
  corrosive:'Коррозия',void:'Бездна',tau:'Тау',true:'Чистый урон',cinematic:'Кинематографический урон',
  shieldDrain:'Поглощение щитов',healthDrain:'Поглощение здоровья',energyDrain:'Поглощение энергии'
};
export const damageName = key => damageNames[key] || key;

// Keep the exact public label available rather than mistranslating a special mechanic.
const names = {
  'Base Profile':'Базовый профиль', 'Normal Attack':'Обычная атака', 'Incarnon Form':'Форма Инкарнон',
  'Incarnon Form AoE':'Инкарнон: по области', 'Incarnon Form Radial Attack':'Инкарнон: радиальная атака',
  'Normal Radial Attack':'Обычная радиальная атака', 'Slam Attack':'Удар в прыжке', 'Heavy Slam Attack':'Тяжёлый удар в прыжке',
  'Heavy Attack':'Тяжёлая атака', 'Charged Shot':'Заряженный выстрел', 'Uncharged Shot':'Без заряда',
  'Alt-Fire':'Альтернативный огонь', 'Alt-Fire AoE':'Альт. огонь: по области', 'Alt-Fire Explosion':'Альт. огонь: взрыв',
  'Alt-Fire Glaive':'Бросок глефы', 'Glaive Radial Attack':'Взрыв глефы', 'Explosion':'Взрыв',
  'Radial Attack':'Радиальная атака', 'Fully Spooled':'После раскрутки', 'Throw':'Бросок',
  'Throw Bounce Explosion':'Взрыв при отскоке', 'Throw Recall Explosion':'Взрыв при возврате',
  'Charged Throw':'Заряженный бросок', 'Charged Throw Bounce Explosion':'Заряженный бросок: отскок',
  'Charged Throw Recall Explosion':'Заряженный бросок: возврат', 'Grenade Impact':'Попадание гранаты',
  'Grenade Detonation':'Подрыв гранаты','Grenade Explosion':'Взрыв гранаты','Projectile Impact':'Попадание снаряда',
  'Rocket Impact':'Попадание ракеты', 'Rocket Explosion':'Взрыв ракеты','Rocket Detonation':'Подрыв ракеты',
  'Semi-Auto Mode':'Полуавтоматический огонь','Semi-Auto':'Полуавтоматический огонь','Semi':'Одиночный огонь',
  'Full Auto Mode':'Автоматический огонь','Auto':'Автоматический огонь','Quick Shot':'Быстрый выстрел',
  'Ranged Attack':'Дальняя атака','Spear Throw':'Бросок копья','Burst':'Очередь','Burst Shot':'Выстрел очередью',
  'Burst Mode':'Стрельба очередями','Beam':'Луч','Buckshot':'Картечь', 'Primary':'Основной огонь',
  'Single Pellet':'Одна дробина','Direct Hit':'Прямое попадание','AoE':'По области',
  'Incarnon Form Charged Shot':'Инкарнон: заряженный выстрел','Charged Shot Explosion':'Взрыв заряженного выстрела',
  'Sustained Fire':'Непрерывный огонь','Glass Explosion':'Взрыв стекла','Single Rocket Impact':'Попадание одной ракеты',
  'Single Rocket Explosion':'Взрыв одной ракеты','Cluster Bomb Explosion':'Взрыв кассетной бомбы',
  'Toxin Cloud':'Токсичное облако','Initial Blast':'Начальный взрыв','Bubble Collapse':'Схлопывание сферы',
  'Air Burst Projectile':'Снаряд воздушного подрыва','Air Burst Explosion':'Воздушный подрыв',
  'Charge Attack':'Заряженная атака','Secondary Fire':'Альтернативный огонь'
};
export const modeName = (name,i=0) => names[name] || `Атака ${i+1} · ${name}`;
const fmt = new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2});
export function metric(value,unit='') {
  if(typeof value !== 'number' || !Number.isFinite(value)) return 'Нет данных';
  const digits=value > 0 && value < 0.005 ? '<0,01' : fmt.format(value);
  return unit==='×' ? unit+digits : digits+unit;
}
const guns = new Set(['Primary','Secondary','Arch-Gun','SentinelWeapons']);
export function legacyProfile(item) {
  // A pre-upgrade cache still opens offline. Preserve known crit/status and never fill damage with zero.
  if(['Warframes','Archwing'].includes(item.category)) return {kind:'frame'};
  const melee=['Melee','Arch-Melee'].includes(item.category);
  if(!melee && !guns.has(item.category)) return null;
  const pct = n => typeof n==='number' && Number.isFinite(n) ? n*100 : undefined;
  return {kind:melee?'melee':'gun',modes:[{name:'Base Profile',crit_chance:pct(item.criticalChance),crit_mult:item.criticalMultiplier,status_chance:pct(item.statusChance)}]};
}
