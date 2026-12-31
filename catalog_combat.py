"""Safe, bounded projection of the public WFCD warframe-items combat profiles.

WFCD top-level crit/proc chances are fractions; attacks[] chances are percentages.
Top-level damage and individual modes need not describe the same attack. Never
add separate hits, radial attacks or Incarnon modes together. No modded DPS.
"""
from __future__ import annotations

from math import isfinite

WEAPONS = frozenset(('Primary', 'Secondary', 'Melee', 'Arch-Gun', 'Arch-Melee', 'SentinelWeapons'))
FRAMES = frozenset(('Warframes', 'Archwing'))
TYPES = frozenset('impact puncture slash heat cold electricity toxin blast radiation gas magnetic viral corrosive void tau cinematic shieldDrain healthDrain energyDrain true'.split())


def _num(value):
    return type(value) in (float, int) and 0 <= value <= 10**9 and isfinite(value)


def _values(record, fields):
    return {key: record[key] for key in fields if _num(record.get(key))}


def _damage(record, *, total=None):
    if not isinstance(record, dict):
        return {'total': total} if _num(total) else {}
    components = {k: v for k, v in record.items() if k in TYPES and _num(v) and v > 0}
    out = {'damage': components} if components else {}
    explicit = total if _num(total) else record.get('total')
    if _num(explicit):
        out['total'] = explicit
    elif record and all(k in TYPES and _num(v) for k, v in record.items()):
        out['total'] = round(sum(record.values()), 6)
    return out


def combat_profile(category, item):
    if category in FRAMES:
        return {'kind': 'frame', **_values(item, ('health', 'shield', 'armor', 'power', 'sprintSpeed'))}
    if category not in WEAPONS:
        return None
    melee = category in ('Melee', 'Arch-Melee')
    profile = {'kind': 'melee' if melee else 'gun',
               **_values(item, ('range', 'heavyAttackDamage', 'windUp', 'comboDuration') if melee else
                        ('magazineSize', 'reloadTime', 'multishot'))}
    modes = []
    attacks = item.get('attacks')
    for attack in attacks[:24] if isinstance(attacks, list) else ():
        if not isinstance(attack, dict) or not isinstance(attack.get('name'), str) or not attack['name'].strip():
            continue
        mode = {'name': attack['name'].strip()[:100], **_damage(attack.get('damage')),
                **_values(attack, ('speed', 'crit_chance', 'crit_mult', 'status_chance'))}
        if len(mode) > 1:
            modes.append(mode)
    if not modes:
        base = _damage(item.get('damage'), total=item.get('totalDamage'))
        for dest, key, scale in (('crit_chance','criticalChance',100), ('status_chance','procChance',100),
                                 ('crit_mult','criticalMultiplier',1), ('speed','fireRate',1)):
            if _num(item.get(key)):
                base[dest] = item[key] * scale
        if base:
            modes.append({'name':'Base Profile', **base})
    profile['modes'] = modes
    return profile

