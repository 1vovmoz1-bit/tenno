"""Read-only fishing/mining conditions, from Warframe Wiki; identities from WFCD.

Source: https://wiki.warframe.com/w/Fishing and https://wiki.warframe.com/w/Mining
No market tradability or item identity is inferred from this reference data.
"""
from __future__ import annotations

FISH_SOURCE = 'https://wiki.warframe.com/w/Fishing'
MINING_SOURCE = 'https://wiki.warframe.com/w/Mining'
ZONES = {'E': 'Равнины Эйдолона', 'V': 'Долина Сфер',
         'C': 'Камбионский дрейф', 'D': 'Дувири'}
SPEARS = {
    'E': 'Копья Хай-Лук: Lanzo / Tulok / Peram',
    'V': 'Электрическое копьё Shockprod / Stunna',
    'C': 'Заражённое копьё Spari / Ebisu (для экзокрина)',
    'D': 'Золотая пасть: мини-игра рыбалки Дувири',
}
FISH: dict[str, dict] = {}
MINERALS: dict[str, dict] = {}

# zone;habitat;phase;bait;names
# Empty bait means no special bait is required by the published species table.
FISH_GROUPS = '''
E;Озеро;День;;Mawfish
E;Озеро;День и ночь;;Charc Eel
E;Озеро · место с рябью на воде;Ночь;Norg Bait;Norg
E;Пруды;День;;Yogwun,Khut-Khut
E;Пруды;День и ночь (чаще ночью);;Mortus Lungfish
E;Пруды;Ночь;Cuthol Bait;Cuthol
E;Океан;День и ночь;;Goopolla
E;Океан;День;;Tralok
E;Океан;День и ночь;Twilight Bait;Sharrac,Karkina
E;Океан;День и ночь;Murkray Bait;Murkray
E;Океан;Ночь;Glappid Bait;Glappid
V;Озеро;Тепло;;Echowinder,Kriller
V;Озеро;Холод;;Sapcaddy
V;Озеро;Тепло;Longwinder Bait;Longwinder
V;Пруды;Тепло;;Eye-Eye,Brickie
V;Пруды;Холод;;Tink
V;Пруды;Холод;Narrow-Spectrum Bait;Recaster
V;Пруды;Холод;Tromyzon Bait;Tromyzon
V;Пещерные водоёмы;Тепло и холод;;Scrubber,Mirewinder
V;Пещерные водоёмы;Тепло и холод;Charamote Bait;Charamote
V;Пещерные водоёмы;Тепло и холод;Synathid Bait;Synathid
C;Поверхность;Фэсс и Вом;;Kymaeros
C;Поверхность;Фэсс;;Cryptosuctus
C;Поверхность;Вом;;Lobotriscid
C;Поверхность;Фэсс;Fass Residue;Ostimyr
C;Поверхность;Вом;Fass Residue;Glutinox
C;Поверхность;Вом;Processed Fass Residue;Aquapulmo
C;Поверхность;Фэсс и Вом;Processed Fass Residue;Flagellocanth
C;Пещеры;Фэсс и Вом;;Barbisteo,Amniophysi
C;Пещеры;Фэсс и Вом;Fass Residue;Vitreospina
C;Пещеры;Фэсс и Вом;Vome Residue;Duroid,Chondricord
C;Пещеры;Вом;Processed Vome Residue;Myxostomata
D;Водоёмы Дувири;Рыбалка Дувири;;Haav,Inaak,Namaes,Seonn,Xiran
'''
FISH_ALIASES = {'murkray': 'Мюркрей', 'norg': 'Норг', 'glappid': 'Глаппид', 'amniophysi': 'Амниофиз'}
for line in FISH_GROUPS.strip().splitlines():
    zone, habitat, phase, bait, names = line.split(';')
    for name in names.split(','):
        key = name.casefold()
        if key in FISH:
            raise ValueError('Duplicate fish guide entry: ' + name)
        FISH[key] = {'name': name, 'guide_category': 'Fish', 'zone': ZONES[zone], 'habitat': habitat,
                     'phase': phase, 'bait': bait or 'Не требуется',
                     'equipment': 'Копьё Peram (Хай-Лук)' if key == 'norg' else SPEARS[zone], 'guide_source': FISH_SOURCE,
                     'search_alias': FISH_ALIASES.get(key, '')}

# zone;category;rarity;names. Cambion Drift ore veins are yellow, not red.
MINERAL_GROUPS = '''
E;Ores;Обычная;Coprun,Pyrol
E;Ores;Необычная;Ferros
E;Ores;Редкая;Auron
V;Ores;Обычная;Axidite,Travoride
V;Ores;Необычная;Venerol
V;Ores;Редкая;Hesperon
C;Ores;Обычная;Adramalium,Bapholite
C;Ores;Необычная;Namalon
C;Ores;Редкая;Thaumica
E;Gems;Обычная;Azurite,Devar
E;Gems;Необычная;Veridos
E;Gems;Редкая;Crimzian
E;Gems;Очень редкая;Sentirum,Nyth
V;Gems;Обычная;Phasmin,Noctrul
V;Gems;Необычная;Goblite
V;Gems;Редкая;Amarast
V;Gems;Очень редкая;Zodian,Thyst
C;Gems;Обычная;Dagonic,Tiametrite
C;Gems;Необычная;Heciphron
C;Gems;Редкая;Necrathene
C;Gems;Очень редкая;Embolos,Xenorhast
'''
for line in MINERAL_GROUPS.strip().splitlines():
    zone, category, rarity, names = line.split(';')
    vein = ('Жёлтые жилы' if zone == 'C' else 'Красные жилы') if category == 'Ores' else 'Синие жилы'
    for name in names.split(','):
        key = name.casefold()
        if key in MINERALS:
            raise ValueError('Duplicate mineral guide entry: ' + name)
        MINERALS[key] = {'name': name, 'guide_category': category, 'zone': ZONES[zone],
                         'habitat': vein, 'phase': 'В любое время',
                         'equipment': 'Sunpoint Plasma Drill (Смоукфингер, Фортуна)',
                         'rarity': rarity, 'guide_source': MINING_SOURCE,
                         'search_alias': {'pyrol':'Пирол', 'azurite':'Азурит'}.get(key, '')}
        refined = {'pyrol': 'Pyrotic Alloy', 'azurite': 'Tear Azurite'}.get(key)
        if refined:
            MINERALS[key]['refinement'] = refined


def guide_for(category: str, name: str) -> dict | None:
    """Lookup by exact WFCD species/mineral name; never guess from substring."""
    if not isinstance(name, str):
        return None
    entry = FISH.get(name.casefold()) if category == 'Fish' else (
        MINERALS.get(name.casefold()) if category == 'Resources' else None)
    return entry.copy() if entry else None
