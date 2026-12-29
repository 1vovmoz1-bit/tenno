"""Local, display-only projection of an already verified inventory export."""
import hashlib
import json
import math
import secrets

from item_metadata import _normalized_ref
from item_names import localized_names, public_title


def _integer(value):
    return value if type(value) is int and 0 <= value <= 2**31 - 1 else None


def _label(value):
    return public_title(value)[:100]


def _properties(fp):
    # Encoded buffs/Value rolls are not final signed magnitudes. Only accept
    # explicitly labelled display values, including their unit and effect.
    attrs = fp.get('attributes')
    if not isinstance(attrs, list):
        return []
    result = []
    for attr in attrs[:4]:
        if not isinstance(attr, dict):
            continue
        name = _label(localized_names(attr, fallback='')['name'])
        value, unit, positive = attr.get('value'), attr.get('unit'), attr.get('positive')
        if (name and type(value) in (float, int) and abs(value) < 1e9 and math.isfinite(value)
                and unit in ('%', 'x', '', 'м', 'с') and isinstance(positive, bool)):
            result.append(dict(name=name, value=value, unit=unit, positive=positive))
    return result


def _instance(record, count):
    fp = record.get('UpgradeFingerprint')
    if isinstance(fp, str):
        try:
            fp = json.loads(fp)
        except (ValueError, RecursionError):
            fp = None
    if not isinstance(fp, dict):
        fp = {}
    flag = fp.get('veiled')
    state = fp.get('riven_state')
    if isinstance(flag, bool):
        explicit = 'veiled' if flag else 'unveiled'
        state = explicit if state in (None, explicit) else 'unknown'
    if state not in ('veiled', 'unveiled'):
        state = 'unknown'
    revealed = state == 'unveiled'
    compat = fp.get('compat') if revealed else None
    return dict(count=count, riven_state=state, rank=_integer(fp.get('lvl')),
                cycles=_integer(fp.get('rerolls')), polarity=_label(fp.get('polarity')),
                family=_label(fp.get('family')), weapon=_label(fp.get('weapon')) if revealed else '',
                weapon_ref=compat if isinstance(compat, str) and compat.startswith('/Lotus/') else '',
                attributes=_properties(fp) if revealed else [])


def extract_rivens(root):
    rows, seen = [], {}
    for section in ('Upgrades', 'RawUpgrades'):
        for record in root[section]:
            ref = record.get('ItemType')
            count = _integer(record.get('ItemCount', 1))
            if not count or not isinstance(ref, str) or not _normalized_ref(ref).startswith('/lotus/upgrades/mods/randomized/'):
                continue
            uid = record.get('ItemId')
            if isinstance(uid, dict):
                uid = uid.get('$oid')
            uid = uid.strip().lower() if isinstance(uid, str) and count == 1 else ''
            row = _instance(record, count)
            if uid and uid in seen:
                # Repeated records never create extra copies. Conflicting
                # records cannot establish even the state of disclosure.
                prior = seen[uid]
                if any(prior[k] != v for k, v in row.items()):
                    prior.update(_instance({}, 1), uncertain=True)
                continue
            key = hashlib.sha256(uid.encode('utf-8', 'replace')).hexdigest() if uid else secrets.token_hex(16)
            row.update(key='import-' + key, uncertain=not uid)
            rows.append(row)
            if uid:
                seen[uid] = row
    return rows


def display_rivens(rows, metadata):
    result = []
    for row in rows:
        data = row.copy()
        ref = data.pop('weapon_ref')
        if ref:
            meta = metadata.get(_normalized_ref(ref))
            data['weapon'] = localized_names(meta, {'name': data['weapon']}, fallback='')['name']
        result.append(data)
    return result
