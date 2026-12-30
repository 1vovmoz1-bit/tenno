"""Resolve in-game ItemType values with WFCD game data (not WFM listings).

WFHelper uses the @wfcd/items data package and Public Export. Here we consume
its published per-category JSON directly without requiring Node or WFHelper.
Only public names/categories/tradable flags are cached, never user inventory.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import time
from threading import BoundedSemaphore
from pathlib import Path
from urllib.request import Request, urlopen

ROOT_URL = 'https://raw.githubusercontent.com/WFCD/warframe-items/master/data/json/'
DATA_DIR = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'TennoTrade' / 'wfcd_data'
CATEGORIES = ('Relics', 'Components', 'Resources', 'Mods', 'Misc', 'Primary',
              'Secondary', 'Melee', 'Warframes', 'Arcanes', 'Gear', 'Fish', 'Skins', 'Arch-Gun',
              'Arch-Melee', 'Archwing', 'Pets', 'Sentinels', 'SentinelWeapons')
TTL = 7 * 86400
MAX_DATA = 32_000_000
# Shared by inventory enrichment and encyclopedia reads. Cache hits need no slot.
WFCD_SOURCE_SLOTS = BoundedSemaphore(2)


def _normalized_ref(ref: str) -> str:
    # StoreItems are reference wrappers for the same unique in-game asset.
    # No fuzzy names or substring guesses are accepted.
    ref = ref.lower()
    if ref.startswith('/lotus/storeitems/'):
        ref = '/lotus/' + ref[len('/lotus/storeitems/'):]
    return ref


def _read_data(category: str, *, directory: Path, refresh: bool, upgrade_missing_images: bool = False, upgrade_missing_descriptions: bool = False, build_rules=False) -> list[dict]:
    path = directory / f'{category}.json'
    def cached():
        try:
            obj = json.loads(path.read_text(encoding='utf-8'))
            return obj if isinstance(obj, list) else None
        except (OSError, ValueError, UnicodeError):
            return None
    if not refresh and path.is_file() and time.time() - path.stat().st_mtime < TTL:
        old = cached()
        if old is not None:
            # A fresh cache is authoritative, including older WFCD fixtures
            # that have no imageName. A missing icon must NEVER silently turn
            # deterministic/offline name resolution into a network request.
            # The application may explicitly ask to upgrade legacy icon data.
            has_images = any(row.get('imageName') for row in old if isinstance(row, dict))
            has_descriptions = any(row.get('description') or row.get('levelStats')
                                   for row in old if isinstance(row, dict))
            missing_images = upgrade_missing_images and not has_images
            missing_mod_descriptions = (upgrade_missing_descriptions and category == 'Mods'
                                        and not has_descriptions)
            missing_rules = build_rules and not any('compatName' in row if category == 'Mods'
                                                     else 'productCategory' in row for row in old if isinstance(row, dict))
            if not missing_images and not missing_mod_descriptions and not missing_rules:
                return old
    try:
        req = Request(ROOT_URL + category + '.json', headers={'User-Agent': 'TENNO-TRADE/0.5.4', 'Accept':'application/json'})
        with WFCD_SOURCE_SLOTS:
            with urlopen(req, timeout=30) as response:
                # Guard against unexpected payload sizes.
                raw = response.read(MAX_DATA + 1)
            if len(raw) > MAX_DATA:
                raise ValueError('WFCD metadata response is too large')
            items = json.loads(raw)
            del raw
            if not isinstance(items, list) or not items:
                raise ValueError('WFCD returned an empty or invalid category')
            clean = []
            for item in items:
                if not isinstance(item, dict): continue
                ref, name = item.get('uniqueName'), item.get('name')
                if not isinstance(ref, str) or not ref.startswith('/Lotus/') or not isinstance(name, str) or not name.strip():
                    continue
                row = {'uniqueName':ref,'name':name.strip(),'category':category}
                # Preserve the exact WFCD media key for the local image cache.
                if isinstance(item.get('imageName'), str):
                    row['imageName'] = item['imageName']
                for media_field in ('rarity', 'polarity', 'type', 'baseDrain', 'fusionLimit'):
                    value = item.get(media_field)
                    if isinstance(value, str) and media_field in ('rarity', 'polarity', 'type'):
                        row[media_field] = value[:80]
                    elif type(value) is int and media_field in ('baseDrain', 'fusionLimit') and 0 <= value <= 100:
                        row[media_field] = value
                if category in ('Warframes', 'Primary', 'Secondary', 'Melee', 'Pets', 'Sentinels', 'Mods'):
                    for field in ('compatName', 'productCategory'):
                        if isinstance(item.get(field), str):
                            row[field] = item[field][:100]
                    for field in ('isExilus', 'isUtility', 'excludeFromCodex'):
                        if type(item.get(field)) is bool:
                            row[field] = item[field]
                    if type(item.get('slot')) is int:
                        row['slot'] = item['slot']
                    if category == 'Mods' and type(item.get('baseDrain')) is int and -100 <= item['baseDrain'] < 0:
                        row['baseDrain'] = item['baseDrain']
                if type(item.get('tradable')) is bool:
                    row['tradable']=item['tradable']
                description=item.get('description')
                if isinstance(description,str) and description.strip():
                    row['description']=description.strip()[:900]
                level_stats=item.get('levelStats')
                if isinstance(level_stats,list):
                    cleaned=[]
                    for level in level_stats[:15]:
                        stats=level.get('stats') if isinstance(level,dict) else None
                        cleaned.append([v.strip()[:220] for v in stats[:8] if isinstance(v,str)]
                                       if isinstance(stats,list) else [])
                    row['levelStats']=cleaned
                if category == 'Components' and isinstance(item.get('parentUniqueNames'), list):
                    row['parents'] = [v for v in item['parentUniqueNames'] if isinstance(v,str)][:10]
                clean.append(row)
            if not clean: raise ValueError('No named items in WFCD response')
            del items, item
        directory.mkdir(parents=True, exist_ok=True)
        tmp=path.with_suffix('.tmp')
        try:
            tmp.write_text(json.dumps(clean,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)
        return clean
    except (OSError, ValueError, TimeoutError, json.JSONDecodeError):
        old=cached()
        if old is not None: return old
        raise


def _is_blueprint(name: str, game_ref: str) -> bool:
    return 'blueprint' in name.lower() or game_ref.lower().endswith('blueprint')


def _compose_blueprint_name(name: str, parent: str | None, ref: str) -> str:
    # Some WFCD Components are named merely "Chassis" or "Helmet".
    # Build parent prefix only from a unique, explicit parent reference.
    if not parent:
        return name
    if name.casefold() in ('blueprint', 'chassis', 'systems', 'neuroptics', 'helmet', 'barrel', 'receiver', 'stock', 'handle', 'blade'):
        return parent + ' ' + name
    return name


def resolve_metadata(categories: tuple[str, ...] = CATEGORIES, *, directory: Path = DATA_DIR, refresh: bool = False, upgrade_missing_images: bool = False, upgrade_missing_descriptions: bool = False) -> tuple[dict[str, dict], list[str]]:
    """Resolve cached WFCD item identities deterministically by default.

    Only refresh=True or upgrade_missing_images=True allows network access
    while a valid fresh cache exists. Ambiguous mappings are never guessed.
    """
    index={}; ambiguous=set(); errors=[]
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix='WFCD metadata') as pool:
        futures={pool.submit(_read_data, name, directory=directory, refresh=refresh,
                             upgrade_missing_images=upgrade_missing_images,
                             upgrade_missing_descriptions=upgrade_missing_descriptions):name for name in categories}
        for fut in as_completed(futures):
            category = futures.pop(fut)
            try:
                for record in fut.result():
                    if not isinstance(record, dict):
                        continue
                    ref, name = record.get('uniqueName'), record.get('name')
                    if not isinstance(ref, str) or not isinstance(name, str):
                        continue
                    if 'category' not in record:
                        record = dict(record, category=category)
                    key = _normalized_ref(ref)
                    old = index.setdefault(key, record)
                    if old['name'].casefold() != name.casefold():
                        ambiguous.add(key)
            except Exception:
                errors.append(category)
    for ref in ambiguous:
        index.pop(ref,None)
    resolved={}
    for ref,row in index.items():
        label=row['name']
        if row['category']=='Components':
            parents=[index.get(_normalized_ref(path)) for path in row.get('parents',[])]
            parents=[parent['name'] for parent in parents if parent]
            label=_compose_blueprint_name(label, parents[0] if len(set(parents))==1 else None, ref)
        fallback_name = None
        if row['category'] == 'Components' and not row.get('imageName'):
            parents = [index.get(_normalized_ref(path)) for path in row.get('parents', [])]
            candidates = {parent['imageName'] for parent in parents if parent and parent.get('imageName')}
            if len(candidates) == 1:
                fallback_name = candidates.pop()
        resolved[ref]={'name':label,'category':row['category'], 'tradable':row.get('tradable'),
                       'imageName':row.get('imageName'), 'parentImageName':fallback_name,
                       'description':row.get('description',''),
                       'levelStats':row.get('levelStats',[]),
                       'rarity':row.get('rarity'), 'polarity':row.get('polarity'),
                       'type':row.get('type'), 'baseDrain':row.get('baseDrain'),
                       'fusionLimit':row.get('fusionLimit')}
    # The inventory API can use an unrefined base uniqueName while WFCD
    # describes each refinement as Bronze/Silver/Gold/Platinum. Resolve only
    # the *relic identity* if all known variants agree; never invent a grade.
    grades = ('bronze', 'silver', 'gold', 'platinum')
    potential = {}
    for ref, row in resolved.items():
        if '/types/game/projections/' not in ref:
            continue
        for grade in grades:
            if ref.endswith(grade):
                base = ref[:-len(grade)]
                label = row['name']
                import re
                label = re.sub(r'\s*\((?:Intact|Exceptional|Flawless|Radiant)\)\s*$', '', label, flags=re.I)
                potential.setdefault(base, []).append((label, row.get('tradable')))
                break
    for base, matches in potential.items():
        if base in resolved:  # Exact game-ref entry always wins.
            continue
        labels = {name.casefold() for name, _ in matches}
        if len(labels) != 1:
            continue
        flags={flag for _,flag in matches if type(flag) is bool}
        flag=flags.pop() if len(flags)==1 else None
        resolved[base] = {'name': matches[0][0] + ' (качество не определено)',
                          'category': 'Relics', 'tradable': flag,
                          'imageName': next((resolved[k].get('imageName') for k in resolved
                                             if k.startswith(base) and resolved[k].get('imageName')), None)}
    return resolved, sorted(errors)


def metadata_by_name(metadata: dict, name: str) -> dict:
    """Exact WFCD label lookup, plus safe component/blueprint art fallback.

    NEVER guess a WFM tradable ID from a similar name. This is artwork only.
    """
    import re
    key = re.sub(r'\s+', ' ', (name or '').strip()).casefold()
    # Normalize localized/prefixed blueprint names to the WFCD convention.
    for prefix in ('чертёж: ', 'чертеж: ', 'blueprint: '):
        if key.startswith(prefix):
            key = key[len(prefix):].strip() + ' blueprint'
            break
    for ending in (' · чертёж', ' · чертеж'):
        if key.endswith(ending):
            key = key[:-len(ending)] + ' blueprint'
            break
    if not key:
        return {}
    direct = [item for item in metadata.values() if re.sub(r'\s+', ' ', item.get('name','').strip()).casefold() == key]
    if len(direct) == 1:
        return direct[0]
    if len(direct) > 1:
        # Ambiguous labels (different mod variants): no unverified art.
        images = {item.get('imageName') for item in direct}
        if len(images) == 1:
            return direct[0]
        return {}
    # Component and some blueprint art often is not distributed separately.
    # Use a verified Warframe thumbnail only as an explicit fallback.
    root = re.sub(r'\s+(?:chassis|systems|neuroptics|helmet|barrel|receiver|stock|handle|blade|blueprint)(?: blueprint)?$', '', key)
    if root != key:
        matches = [item for item in metadata.values() if item.get('category') == 'Warframes'
                   and item.get('name', '').casefold() == root and item.get('imageName')]
        if len(matches) == 1:
            return {'name': name, 'category': 'Components', 'imageName': None,
                    'parentImageName': matches[0]['imageName'],
                    'artLabel': 'Иллюстрация предмета серии · запасной вариант'}
    return {}


def apply_item_metadata(items, metadata: dict[str,dict]) -> int:
    """Display-only enrichment. Never create a market slug or sell permission."""
    found=0
    for it in items:
        record=metadata.get(_normalized_ref(it.game_ref))
        if not record:
            continue
        # The added artwork-only datasets must not change market identity,
        # tradeability, or item naming during inventory synchronization.
        if record.get('category') in ('Gear', 'Fish', 'Skins'):
            continue
        found += 1
        it.game_name = record['name']
        if type(record.get('tradable')) is bool:
            it.game_tradable = record['tradable']
        if not it.slug:
            it.name=it.game_name
            if it.game_tradable is False:
                it.tradable=False
    return found


def readable_ref(ref: str) -> str:
    """Fallback LABEL only, not a verified item identity or a market match."""
    import re
    last=(ref or '').split('/')[-1] or 'Unknown'
    # Split CamelCase and letter/digit boundaries; preserve known casing.
    spaced=re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', last)
    spaced=re.sub(r'(?<=[A-Z])(?=[A-Z][a-z])', ' ', spaced)
    spaced=spaced.replace('_',' ').strip()
    if spaced.lower().endswith(' blueprint'):
        spaced=spaced[:-10].strip() + ' · чертёж'
    return spaced or 'Неизвестный предмет'
