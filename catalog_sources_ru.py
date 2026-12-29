"""Localize WFCD acquisition labels at read time, including old caches."""
import re

from world_events import MISSION_RU, PLANET_RU

# A syndicate gate is independent of the equipment mastery requirement.
_RANKS = {
    'Arbiters of Hexis': ('Арбитры Гексиса', {'Authentic': 2, 'Lawful': 3, 'Maxim': 5}),
    'Cephalon Suda': ('Цефалон Суда', {'Intriguing': 2, 'Intelligent': 3, 'Genius': 5}),
    'Steel Meridian': ('Стальной Меридиан', {'Valiant': 2, 'Defender': 3, 'General': 5}),
    'The Perrin Sequence': ('Последовательность Перрина', {'Senior Associate': 2, 'Executive': 3, 'Partner': 5}),
    'Red Veil': ('Красная Вуаль', {'Honored': 2, 'Esteemed': 3, 'Exalted': 5}),
    'New Loka': ('Новая Лока', {'Bountiful': 2, 'Benevolent': 3, 'Flawless': 5}),
    'Entrati (Father)': ('Энтрати · Отец', {'Neutral': 0, 'Stranger': 1, 'Acquaintance': 2,
                                          'Associate': 3, 'Friend': 4, 'Family': 5}),
    'Ostron (Hok)': ('Остронцы · Хок', {'Neutral': 0, 'Offworlder': 1, 'Visitor': 2,
                                       'Trusted': 3, 'Surah': 4, 'Kin': 5}),
    'The Holdfasts (Cavalero)': ('Неукротимые · Кавалеро', {'Neutral': 0, 'Fallen': 1,
                                             'Watcher': 2, 'Guardian': 3, 'Seraph': 4}),
    'Solaris United (Legs)': ('Объединение Солярис · Ноги', {'Old Mate': 5}),
    'Vox Solaris': ('Глас Солярис', {'Agent': 2, 'Hand': 3}),
    'NecraLoid (Loid)': ('Некралоид · Лоид', {'Clearance Modus': 1, 'Clearance Odima': 2}),
    'Conclave': ('Конклав', {'Typhoon': 5}),
    'Ventkids': ('Дети Труб', {'Logical': 4}),
    "Kahl's Garrison (Chipper)": ('Гарнизон Кала · Чиппер', {'Encampment': 2, 'Fort': 3, 'Settlement': 4, 'Home': 5}),
    'Operational Supply': ('Оперативное снабжение', {'Collaborator': 1, 'Champion': 3}),
}

PARTS = {
    'Blueprint':'Чертёж', 'Chassis':'Каркас', 'Neuroptics':'Нейрооптика', 'Systems':'Система',
    'Barrel':'Ствол', 'Receiver':'Ствольная коробка', 'Stock':'Приклад', 'Blade':'Клинок',
    'Handle':'Рукоять', 'Link':'Связь', 'Aegis':'Щит', 'Blades':'Клинки', 'Boot':'Ботинок',
    'Chain':'Цепь', 'Core':'Ядро', 'Day Aspect':'Дневной аспект', 'Night Aspect':'Ночной аспект',
    'Decurion Barrel':'Ствол Декуриона', 'Decurion Receiver':'Ствольная коробка Декуриона',
    'Disc':'Диск', 'Engine':'Двигатель', 'Gauntlet':'Перчатка', 'Glove':'Перчатка',
    'Grip':'Рукоять', 'Guard':'Гарда', 'Harness':'Каркас', 'Head':'Головка', 'Hilt':'Эфес',
    'Left Gauntlet':'Левая перчатка', 'Right Gauntlet':'Правая перчатка', 'Limbs':'Плечи',
    'Lower Limb':'Нижнее плечо', 'Upper Limb':'Верхнее плечо', 'Motor':'Мотор',
    'Ornament':'Украшение', 'Pouch':'Подсумок', 'Rivet':'Заклёпка', 'Stars':'Звёзды',
    'String':'Тетива', 'Subcortex':'Подкорка', 'War Blade':'Клинок Войны',
    'War Hilt':'Рукоять Войны', 'Wings':'Крылья',
}

_QUEST = {
    'The Archwing':'Арчвинг', 'The New War':'Новая война', 'The War Within':'Война внутри',
    'The Deadlock Protocol':'Протокол «Мёртвая точка»', 'The Glast Gambit':'Гамбит Гласта',
    'The Jordas Precept':'Протокол Джордаса', 'The Limbo Theorem':'Теорема Лимбо',
    'The New Strange':'Новые загадки', 'The Silver Grove':'Серебряная роща',
    'The Waverider':'Укротительница волн', 'Vox Solaris':'Глас Солярис', 'Stolen Dreams':'Похищенные мечты',
    'Call of the Tempestarii':'Зов Темпестарии', 'Chains of Harrow':'Цепи Харроу',
    'Erra':'Эрра', 'Heart of Deimos':'Сердце Деймоса', 'Hidden Messages':'Скрытые сообщения',
    'Mask of the Revenant':'Маска Ревенанта', "Octavia's Anthem":'Гимн Октавии',
    'Sands of Inaros':'Пески Инароса', "Saya's Vigil":'Дозор Сайи', 'Daily Tribute':'Ежедневная награда',
    'Neptune Junction':'Узел Нептуна', 'Pluto Junction':'Узел Плутона', 'Uranus Junction':'Узел Урана',
}
_LABELS = {
    **PLANET_RU, 'Duviri':'Дувири', 'Kuva Fortress':'Крепость Кувы', 'Veil Proxima':'Проксима Вуали',
    'Höllvania':'Хёльвания', 'Eris Mortem':'Эрида Мортем', 'Dark Refractory':'Тёмный рефракторий',
    'Void Storm':'Буря Бездны', 'Steel Path':'Стальной путь', 'Normal':'Обычный режим',
    'Caches':'Тайники', 'Skirmish':'Стычка', 'Infested Salvage':'Сбор заражённых образцов',
    'Shrine Defense':'Оборона святилища', 'Conclave':'Конклав', 'Legacyte Harvest':'Сбор легацитов',
    'Variant Team Annihilation':'Командное уничтожение', 'Sanctuary Onslaught':'Резня в Святилище',
    'Elite Sanctuary Onslaught':'Элитная резня в Святилище', 'Granum Void':'Бездна Грэнума',
    'Extended Granum Void':'Расширенная Бездна Грэнума', 'Nightmare Granum Void':'Кошмарная Бездна Грэнума',
    'Demolisher Boiler':'Подрывник-кипятильщик', 'Demolisher Charger':'Подрывник-бегун',
    'Demolisher Juggernaut':'Подрывник-джаггернаут', 'Captain Vor':'Капитан Вор', 'Jackal':'Шакал',
    'Exploiter Orb':'Сфера Эксплуатации', 'Orokin Storage Container':'Контейнер Орокин',
    'Cephalon Simaris':'Цефалон Симэрис', 'Fomorian Sabotage':'Диверсия на Фоморианце',
    'Shadow Stalker':'Сталкер Теней', 'Kuva Guardian':'Страж Кувы', 'Kuva Jester':'Шут Кувы',
    'Duviri Murmur Invasion Rewards':'Дувири · вторжение Шёпота', 'Void Fissure Corrupted Enemy':'Порабощённый враг в разломе Бездны',
    'Operation: Orphix Venom':'Операция «Яд Орфикса»', 'The Xoris':'Ксорис',
    'Phorid Assassination':'Убийство Форида', 'Mutalist Alad V Assassinate':'Убийство Муталиста Алада V',
    'Jordas Golem Assassinate':'Убийство Голема Джордаса', 'Orokin Derelict Assassinate':'Убийство в Руинах Орокин',
}
for faction, (name, ranks) in _RANKS.items():
    for rank, level in ranks.items():
        _LABELS[f'{faction}, {rank}'] = f'{name} · ранг {level}'
for quest, title in _QUEST.items():
    for verb in ('Complete', 'Unlock through'):
        _LABELS[f'Cephalon Simaris, {verb} {quest}'] = f'Цефалон Симэрис · после «{title}»'
_LABELS['Cephalon Simaris, Defeat the Glassmaker'] = 'Цефалон Симэрис · победа над Стеклодувом'
for mission, title in MISSION_RU.items():
    _LABELS[mission.title()] = title
# Longest first so a vendor+rank and a mission variant stay together in old caches.
_SOURCE = re.compile(r"(?<![\w-])(" + '|'.join(map(re.escape, sorted(_LABELS, key=len, reverse=True))) + r")(?![\w-])")


def source_ru(value):
    """Keep unknown proper names and unverified ranks intact."""
    if not value or value.startswith('Реликвия '):
        return value
    return _SOURCE.sub(lambda match: _LABELS[match[0]], value.replace(' (Quest)', ''))
