"""Public item metadata and a synthetic collection. No account or network access."""
import json
import os
from pathlib import Path

from features.collection_crafting.adapter import collection_items
from features.farm_routes import project_routes
from item_database import load_database
from mod_localization import load_mod_russian


def fixture():
    public_cache = os.environ.get('TENNO_CHECK_FARM_PUBLIC_CATALOG')
    rows, _ = load_database(local_only=True, **({'directory': Path(public_cache)} if public_cache else {}))
    by_name = {r['name']: r for r in rows if r['category'] in ('Fish', 'Gems', 'Ores')}
    names = ['Azurite', 'Pyrol', 'Norg', 'Coprun', 'Devar', 'Ferros', 'Nyth',
             'Sentirum', 'Veridos', 'Crimzian', 'Auron', 'Murkray', 'Glappid', 'Mawfish', 'Amniophysi']
    chosen = [by_name[name] for name in names]
    public_locale = os.environ.get('TENNO_CHECK_FARM_PUBLIC_LOCALE')
    translations = load_mod_russian([row['ref'] for row in chosen], cache_only=True,
                                    **({'file': Path(public_locale)} if public_locale else {}))
    for row in chosen:
        row['name_ru'] = translations.get(row['ref'].lower(), {}).get('name_ru') or row['search_alias']
    counts = {row['ref']: n for row, n in zip(chosen, (4, 7, 0, 6))}
    data = project_routes({'items': collection_items(chosen, quantities=counts)}, rows=chosen)
    data['items'] = data['items'][:len(chosen)]
    targets = [{'id': row['ref'], 'quantity': n} for row, n in zip(chosen, (10, 12, 2, 6))]
    return {'data': data, 'initialTargets': targets}


if __name__ == '__main__':
    print(json.dumps(fixture()))
