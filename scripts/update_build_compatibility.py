"""Regenerate the offline compatibility index. Run from a trusted checkout."""
import json
from pathlib import Path
from urllib.request import urlopen


REVISION = 'ac16a55c1b895c1f5784e45f5f86de10527729db'
SOURCE = 'https://raw.githubusercontent.com/calamity-inc/warframe-public-export-plus/'
TARGET = Path(__file__).resolve().parents[1] / 'features/build_completeness/compatibility.json'


def read(name):
    with urlopen(f'{SOURCE}{REVISION}/Export{name}.json', timeout=30) as reply:
        return json.load(reply)


def generate():
    data = {'revision': REVISION, 'equipment': {}, 'mods': {}}
    for ref, row in (read('Warframes') | read('Weapons') | read('Sentinels')).items():
        product = row.get('productCategory')
        if product in ('LongGuns', 'Pistols', 'Melee', 'Suits', 'Sentinels', 'KubrowPets') and not row.get('sentinel'):
            data['equipment'][ref.lower()] = [product, row.get('maxLevelCap', 30), row.get('compatibilityTags', [])]
    for ref, row in read('Upgrades').items():
        kind = row.get('type')
        tags = row.get('compatibilityTags', [])
        if kind == '---' and 'SNIPER_AMMO' in tags:
            kind = 'PRIMARY'
        if kind in ('SENTINEL', 'KAVAT', 'KUBROW', 'HELMINTH CHARGER'):
            kind = 'COMPANION'
        if kind not in ('AURA', 'WARFRAME', 'MELEE', 'PRIMARY', 'SECONDARY', 'STANCE', 'COMPANION'):
            continue
        if row.get('compat', '').endswith('BeastPetMeleeWeaponBase'):
            continue
        data['mods'][ref.lower()] = [kind, tags, row.get('incompatibilityTags', [])]
    # One asset per line so release updates have reviewable diffs.
    lines = ['{', f'  "revision": "{REVISION}",']
    for group in ('equipment', 'mods'):
        lines.append(f'  "{group}": {{')
        lines.append(',\n'.join('    ' + json.dumps(k) + ': ' + json.dumps(v)
                                for k, v in sorted(data[group].items())))
        lines.append('  },' if group == 'equipment' else '  }')
    text = '\n'.join(lines + ['}', ''])
    assert json.loads(text) == data
    TARGET.write_text(text, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    generate()
