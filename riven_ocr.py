"""Read-only Riven previews. No inventory writes, generated stats or price requests."""
from __future__ import annotations

import base64
import io
import re
from collections import defaultdict
from pathlib import Path

from item_names import localized_names
from relic_scanner import ocr_process_slot, verify_ocr_runtime

_FIELD = re.compile(r'(weapon|оружие|ранг(?: мода)?|(?:mod )?rank|циклы|перебросы|(?:re)?rolls|cycles)(?:\s*[:=]\s*|\s+)(.+)', re.I)
_STAT = re.compile(r'([+−–-])\s*(\d{1,4}(?:[.,]\d{1,3})?)\s*([%мmсsхx]?)\s+([A-Za-zА-Яа-яЁё][^%+−\d]{1,78})', re.I)
_UNIT = {'m':'м', 's':'с', 'х':'x'}
_WEAPONS = {'Primary','Secondary','Melee','Arch-Gun','Arch-Melee','SentinelWeapons'}



# Join wrapped labels only when an exact known alias resolves the text.
_CANONICAL = {
    'critical_damage': ('Critical Damage', 'Критический урон',
        ('critical damage','crit damage','крит. урона','крит. урон','критический урон','критического урона')),
    'critical_chance': ('Critical Chance', 'Шанс критического урона',
        ('critical chance','crit chance','шанс крит. урона','шанс критического урона')),
    'fire_rate': ('Fire Rate', 'Скорострельность',
        ('fire rate','firing rate','скорострельность','к скорострельности','скорострельности')),
    'maximum_ammo': ('Maximum Ammo', 'Максимум патронов',
        ('maximum ammo','max ammo','ammo maximum','максимум патронов','максимальный боезапас')),
}
_ALIAS = {alias: key for key, (_, _, aliases) in _CANONICAL.items() for alias in aliases}
_BOW_NOTE = re.compile(r'\s*\([xх×]\s*2\s*(?:для луков|for bows)\)\s*$', re.I)
_SIGNED = re.compile(r'^[+−–-]\s*\d')


def _attribute(match):
    sign, amount, unit, name = match.groups()
    unit = unit.casefold()
    return dict(name=name, unit=_UNIT.get(unit, unit),
                value=float(amount.replace(',', '.')) * (1 if sign == '+' else -1))


def _read_stat(lines, index):
    parts = [lines[index]]
    for following in lines[index+1:index+3]:
        if _SIGNED.match(following) or _FIELD.fullmatch(following):
            break
        parts.append(following)
    for count in range(len(parts), 0, -1):
        candidate = ' '.join(parts[:count])
        note = _BOW_NOTE.search(candidate)
        match = _STAT.fullmatch(candidate[:note.start()] if note else candidate)
        if not match:
            continue
        attr = _attribute(match)
        key = _ALIAS.get(attr['name'].casefold())
        if key and (not note or key == 'fire_rate') and attr['unit'] == '%':
            attr['stat_id'] = key
            attr['name'] = _CANONICAL[key][int(bool(re.search('[А-Яа-яЁё]', attr['name'])))]
            if note:
                attr['bow_multiplier'] = 2  # informational; never applied here
            return attr, count
    match = _STAT.fullmatch(parts[0])
    if not match:
        return None, 1
    attr = _attribute(match)
    name = attr['name'].casefold()
    if any(alias.startswith(name + ' ') for alias in _ALIAS):
        return None, 1  # truncated known label, not a confirmed property
    return attr, 1


def _weapons(metadata):
    names = {}
    for row in (metadata or {}).values():
        if row.get('category') in _WEAPONS:
            labels = localized_names(row, fallback='')
            for key in ('name_ru', 'name_en'):
                if labels[key]:
                    names[labels[key].casefold()] = labels[key]
    return names


def parse_card(text, weapons=None):
    """Keep unknown values unresolved. Sign alone does not determine benefit."""
    fields = defaultdict(set)
    attrs = []
    titles = set()
    lines = [' '.join(raw.split()) for raw in text.splitlines() if raw.strip()]
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if match := _FIELD.fullmatch(line):
            key, value = match.groups()
            key = key.casefold()
            if key in ('weapon', 'оружие'):
                fields['weapon'].add(value if len(value) <= 72 else None)
            else:
                field = 'rank' if 'ранг' in key or 'rank' in key else 'cycles'
                number = int(value) if re.fullmatch('[0-9]{1,6}', value) else None
                fields[field].add(None if field == 'rank' and number and number > 8 else number)
        elif _SIGNED.match(line):
            attr, consumed = _read_stat(lines,index-1)
            if attr:
                attrs.append(attr)
            index += consumed - 1
        elif weapons and not attrs:
            # A card title can contain a trailing generated affix.
            for candidate in (line, line.rpartition(' ')[0]):
                if candidate.casefold() in weapons:
                    titles.add(weapons[candidate.casefold()])
                    break
    if not fields['weapon']:
        fields['weapon'] = titles
    result = {key: next(iter(fields[key])) if len(fields[key]) == 1 else None
              for key in ('weapon','rank','cycles')}
    if len(attrs) > 4 or len({a.get('stat_id',a['name'].casefold()) for a in attrs}) != len(attrs):
        attrs = []
    return dict(result, attributes=attrs, text=text)


def _read(image, pair):
    """Sparse text blocks let the two columns vary with aspect ratio and scale."""
    from PIL import ImageOps
    import pytesseract
    verify_ocr_runtime()
    gray = ImageOps.autocontrast(ImageOps.grayscale(image))
    scale = min(2, 2400 / gray.width, 1440 / gray.height)
    gray = gray.resize((round(gray.width * scale), round(gray.height * scale)))
    if gray.resize((1, 1)).getpixel((0, 0)) < 128:
        gray = ImageOps.invert(gray)
    with ocr_process_slot():
        data = pytesseract.image_to_data(gray, lang='rus+eng', config='--psm 11',
                                         output_type=pytesseract.Output.DICT, timeout=6)
    lines = defaultdict(list)
    for i, word in enumerate(data['text']):
        if word.strip():
            key = tuple(data[k][i] for k in ('block_num','par_num','line_num'))
            lines[key].append(i)
    columns = [[], []] if pair else [[]]
    for indices in lines.values():
        if min(float(data['conf'][i]) for i in indices) < 60:
            continue
        x = data['left'][indices[0]]
        end = data['left'][indices[-1]] + data['width'][indices[-1]]
        if pair and x < gray.width / 2 < end:
            continue
        col = int(pair and x >= gray.width / 2)
        columns[col].append((data['top'][indices[0]], ' '.join(data['text'][i] for i in indices)))
    return ['\n'.join(line for y, line in sorted(column)) for column in columns]


MAX_PNG = 8 * 1024 * 1024


def _scan_png(raw, pair):
    from PIL import Image, UnidentifiedImageError
    if type(pair) is not bool or not raw or len(raw) > MAX_PNG:
        raise ValueError('Выбери PNG до 8 МБ и режим распознавания.')
    try:
        with Image.open(io.BytesIO(raw), formats=['PNG']) as image:
            if min(image.size) < 40 or max(image.size) > 8192 or image.width * image.height > 16_000_000:
                raise ValueError('Проверь размер снимка, максимум 16 Мп.')
            return _read(image, pair)
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError('Не удалось прочитать PNG.') from exc


def _cards(texts, metadata):
    names = _weapons(metadata)
    return {'cards':[parse_card(s[:2400], names) for s in texts]}


def scan(args, metadata=None):
    if 'texts' in args:
        texts = args['texts']
        if not isinstance(texts, list) or not 1 <= len(texts) <= 2 or any(
                not isinstance(s, str) or len(s) > 2400 for s in texts):
            raise ValueError('Нужны одна или две карточки до 2400 символов каждая.')
    else:
        # Legacy small inline input only. Normal images use the isolated native
        # chooser; never raise MAX_INBOUND for a renderer-supplied megabyte blob.
        raw = args.get('image')
        if not isinstance(raw, str) or len(raw) > 150_000 or type(args.get('pair')) is not bool:
            raise ValueError('Для большого PNG используй кнопку выбора снимка.')
        try:
            texts = _scan_png(base64.b64decode(raw, validate=True), args['pair'])
        except (ValueError,TypeError) as exc:
            raise ValueError('Проверь PNG и режим распознавания.') from exc
    return _cards(texts, metadata)


def scan_file(args, metadata=None):
    # This command is not exposed via the generic renderer IPC allowlist.
    # A user-authorized PNG path comes directly from Electron's file chooser.
    name, pair = args.get('path'), args.get('pair')
    if not isinstance(name,str) or not name or len(name)>32767 or type(pair) is not bool:
        raise ValueError('Выбери PNG до 8 МБ и режим распознавания.')
    path = Path(name)
    if path.suffix.casefold() != '.png':
        raise ValueError('Нужен файл PNG.')
    try:
        with path.open('rb') as f:
            raw=f.read(MAX_PNG+1)
    except OSError as exc:
        raise ValueError('Не удалось открыть выбранный PNG.') from exc
    return _cards(_scan_png(raw,pair), metadata)


# No real RU/EN card fixture establishes a positive visual screen signature.
# EE.log is a hint, not proof: automatic screenshot OCR is unavailable until
# both the Riven card area and the two-column layout are verified on real frames.
AUTO_SCREEN_VERIFIED = False


def capture_pair(valid, metadata=None):
    return None


def capture_single(valid, metadata=None):
    return None
