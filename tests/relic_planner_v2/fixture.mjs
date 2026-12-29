// Synthetic relic contents, prices and inventory for the standalone preview only.
const parts = {
  ash_prime_systems_blueprint: ['Эш Прайм: Чертёж системы', 100, 92],
  lex_prime_barrel: ['Лекс Прайм: Ствол', 15, 3],
  bronco_prime_receiver: ['Бронко Прайм: Приёмник', 15, 2],
  paris_prime_string: ['Парис Прайм: Тетива', 15, 4],
  burston_prime_stock: ['Бёрстон Прайм: Приклад', 15, 2],
  akbronco_prime_link: ['Акбронко Прайм: Соединитель', 45, 5],
  braton_prime_receiver: ['Брэйтон Прайм: Приёмник', 45, 6],
  vectis_prime_stock: ['Вектис Прайм: Приклад', 45, 28],
  nikana_prime_blade: ['Никана Прайм: Клинок', 45, 31],
  nyx_prime_blueprint: ['Никс Прайм: Чертёж', 100, 22],
  volt_prime_systems_blueprint: ['Вольт Прайм: Чертёж системы', 100, 30],
  saryn_prime_chassis_blueprint: ['Сарина Прайм: Чертёж каркаса', 100, 27],
  boar_prime_receiver: ['Боар Прайм: Приёмник', 65, 9],
  soma_prime_receiver: ['Сома Прайм: Приёмник', 65, 8],
};

const ash = 'ash_prime_systems_blueprint';
const lex = 'lex_prime_barrel';
const bronco = 'bronco_prime_receiver';
const paris = 'paris_prime_string';
const burston = 'burston_prime_stock';
const akbronco = 'akbronco_prime_link';
const braton = 'braton_prime_receiver';
const contents = {
  'Axi A1': [bronco, paris, burston, 'vectis_prime_stock', 'nikana_prime_blade', ash],
  'Axi N3': [lex, bronco, burston, akbronco, braton, 'nyx_prime_blueprint'],
  'Axi V8': [paris, burston, bronco, 'boar_prime_receiver', 'soma_prime_receiver', 'volt_prime_systems_blueprint'],
  'Axi S4': [burston, bronco, paris, braton, akbronco, 'saryn_prime_chassis_blueprint'],
  'Axi A2': [burston, paris, bronco, braton, akbronco, ash],
  'Axi A3': [bronco, burston, paris, 'boar_prime_receiver', braton, ash],
  'Axi A4': [paris, bronco, burston, akbronco, 'soma_prime_receiver', ash],
};

const chances = {
  Intact: [25.33, 25.33, 25.34, 11, 11, 2],
  Exceptional: [23.33, 23.33, 23.34, 13, 13, 4],
  Flawless: [20, 20, 20, 17, 17, 6],
  Radiant: [16.67, 16.67, 16.66, 20, 20, 10],
};

export function previewProps(scenario) {
  const checked = Date.now() / 1000 - 60;
  const snapshot = {
    inventory: [
      { id: 'Axi A1', state: 'Flawless', quantity: 3 },
      { id: 'Axi N3', state: 'Intact', quantity: 8 },
      { id: 'Axi V8', state: 'Exceptional', quantity: 2 },
      { id: 'Axi S4', state: 'Radiant', quantity: 1 },
    ],
    traces: 75,
    tables: Object.entries(contents).flatMap(([id, drops]) =>
      Object.entries(chances).map(([state, percentages]) => ({
        id, state, vaulted: id === 'Axi A1',
        rewards: drops.map((part, index) => ({
          id: part, name: parts[part][0], ducats: parts[part][1], chance: percentages[index],
        })),
      })),
    ),
    prices: Object.fromEntries(Object.entries(parts).map(([id, [, , platinum]]) =>
      [id, { platinum, source: 'WFM · тест', checked }],
    )),
    wanted: [ash, lex],
  };
  const initialSquad = ['Axi A2', 'Axi A3', 'Axi A4'].map(id => ({ id, state: 'Radiant' }));
  if (scenario === 'empty') {
    return { snapshot: { inventory: [], traces: 0, tables: [], prices: {}, wanted: [] }, initialSquad: [] };
  }
  if (scenario === 'missing') {
    snapshot.traces = null;
    snapshot.prices[ash].platinum = null;
    snapshot.prices[ash].checked = null;
    snapshot.prices[lex].stale = true;
  }
  if (scenario === 'dates') {
    snapshot.prices[ash].checked -= 1200;
    snapshot.prices[lex].checked = null;
    snapshot.prices.volt_prime_systems_blueprint.checked += 3600;
    return { snapshot, initialSquad: [] };
  }
  if (scenario === 'incomplete') {
    for (const table of snapshot.tables) {
      table.vaulted = null;
      table.rewards[0].chance = null;
      table.rewards[1].ducats = null;
    }
  }
  return { snapshot, initialSquad: scenario === 'solo' ? [] : initialSquad };
}
