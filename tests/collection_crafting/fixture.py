"""Small synthetic inventory for the isolated UI. Recipes are test cases, not game data."""
import json

from core import snapshot_from_root
from features.collection_crafting.adapter import collection_items


def ref(key):
    return '/Lotus/Preview/' + key


def recipe(credits, hours, **parts):
    return {
        'ingredients': [{'id': ref(key), 'quantity': amount} for key, amount in parts.items()],
        'credits': credits,
        'seconds': None if hours is None else hours * 3600,
    }


def fixture():
    rows, quantities = [], {}

    def add(key, name, category, count, formula=None, kind='item', **labels):
        rows.append(dict(ref=ref(key), name=name, category=category, kind=kind,
                         recipe=formula, maxLevel=30, **labels))
        quantities[ref(key)] = count

    add('Wukong', 'Wukong Prime', 'Warframes', 1,
        recipe(25000, 72, WukongBP=1, Chassis=1, Systems=1, Neuroptics=1, Cell=2),
        name_ru='Вуконг Прайм', name_en='Wukong Prime', search_aliases=['Царь обезьян'])
    add('Rhino', 'Рино Прайм', 'Warframes', 0,
        recipe(25000, 72, RhinoBP=1, RhinoChassis=1, RhinoSystems=1, RhinoNeuroptics=1, Cell=3),
        name_en='Rhino Prime')
    add('Paris', 'Парис Прайм', 'Primary', 1,
        recipe(15000, 12, ParisBP=1, Grip=1, Cell=1))
    add('Skana', 'Скана', 'Melee', 0, recipe(None, None, SkanaBP=1, Alloy=150))
    add('Lex', 'Лекс Прайм', 'Secondary', 0)
    add('Mag', 'Мэг', 'Warframes', 1)
    add('Orthos', 'Ортос Прайм', 'Melee', 1)
    for key, name, count in [('WukongBP', 'Вуконг Прайм', 1), ('RhinoBP', 'Рино Прайм', 1),
                             ('ChassisBP', 'Каркас Вуконга Прайм', 1),
                             ('ParisBP', 'Парис Прайм', 0), ('SkanaBP', 'Скана', 1)]:
        add(key, name + ' · чертёж', 'Чертежи', count, kind='blueprint')
    add('Chassis', 'Каркас Вуконга Прайм', 'Детали', 0,
        recipe(15000, 12, ChassisBP=1, Alloy=500, Polymer=250), 'component')
    for key, name in [('Systems', 'Система Вуконга Прайм'), ('Neuroptics', 'Нейрооптика Вуконга Прайм'),
                      ('RhinoChassis', 'Каркас Рино Прайм'), ('RhinoSystems', 'Система Рино Прайм'),
                      ('RhinoNeuroptics', 'Нейрооптика Рино Прайм'), ('Grip', 'Рукоять Париса Прайм')]:
        add(key, name, 'Детали', 1, kind='component')
    for key, name, count in [('Cell', 'Элемент питания Орокин', 3), ('Alloy', 'Сплавы', 420),
                             ('Polymer', 'Полимеры', 850)]:
        add(key, name, 'Ресурсы', count, kind='component')

    snapshot = snapshot_from_root({
        'MiscItems': [],
        'Suits': [{'ItemType': ref('Wukong')}],
        'XPInfo': [{'ItemType': ref(key), 'XP': xp} for key, xp in
                   [('Rhino', 900000), ('Paris', 210000), ('Lex', 450000), ('Mag', 900000)]],
    })
    return {'items': collection_items(rows, snapshot, quantities=quantities),
            'targets': [{'id': ref(key), 'quantity': 1} for key in ('Wukong', 'Rhino')]}


if __name__ == '__main__':
    print(json.dumps(fixture(), ensure_ascii=False))
