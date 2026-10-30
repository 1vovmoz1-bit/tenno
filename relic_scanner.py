"""Read-only screen OCR for relic rewards.

This module never opens game files, processes, memory, network sockets used by the
client, or sends any input to the game. It only accepts a PIL image and a PUBLIC
market catalog. Any low-confidence result stays unresolved.
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterable
import os
import re
import shutil
import unicodedata
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

# Proportions of the central 4-choice reward row, USER-CALIBRATABLE.
# Restrict OCR to the reward labels; the earlier 38–66% band also captured
# players' names and the gameplay HUD beneath the selection cards.
# The horizontal bounds also align the four crops to the actual four
# reward columns instead of cutting reward names across adjacent slots.
DEFAULT_ROI = (0.205, 0.40, 0.855, 0.48)
SLOT_COUNT = 4


@dataclass(frozen=True)
class RewardMatch:
    raw: str
    name: str = ""
    slug: str = ""
    score: float = 0.0
    ducats: int | None = None
    problem: str = ""


def normalize_name(value: str) -> str:
    value = unicodedata.normalize('NFKC', value or '').casefold().replace('ё', 'е')
    value = re.sub(r'[^\w\s]', ' ', value, flags=re.UNICODE)
    return ' '.join(value.split())


def validate_roi(roi: Iterable[float]) -> tuple[float, float, float, float]:
    try:
        a, b, c, d = (float(v) for v in roi)
    except (TypeError, ValueError) as ex:
        raise ValueError('Область сканирования должна содержать 4 числа') from ex
    if not (0 <= a < c <= 1 and 0 <= b < d <= 1):
        raise ValueError('Неверные границы области сканирования')
    if c-a < .35 or d-b < .035:
        raise ValueError('Выдели всю полосу с четырьмя наградами')
    return (a, b, c, d)


def crop_reward_slots(image, roi=DEFAULT_ROI):
    """Crop FOUR strips of screenshot; input image is never modified or saved."""
    x0, y0, x1, y1 = validate_roi(roi)
    w, h = image.size
    left, right = round(x0*w), round(x1*w)
    top, bottom = round(y0*h), round(y1*h)
    if w < 300 or h < 200 or right-left < 200 or bottom-top < 10:
        raise ValueError('Слишком маленький снимок или область сканирования')
    return [image.crop((round(left+(right-left)*i/4), top,
                        round(left+(right-left)*(i+1)/4), bottom))
            for i in range(SLOT_COUNT)]


def locate_tesseract() -> str:
    """Prefer the portable OCR runtime next to the Windows EXE.

    Works both from a source checkout and from a PyInstaller onedir bundle.
    Does not run installers, elevate privileges, or touch the game client.
    """
    import sys
    portable_dirs = []
    if getattr(sys, 'frozen', False):
        portable_dirs.append(Path(sys.executable).resolve().parent / 'tools' / 'tesseract')
        portable_dirs.append(Path(getattr(sys, '_MEIPASS', '')) / 'tools' / 'tesseract')
    portable_dirs.append(Path(__file__).resolve().parent / 'tools' / 'tesseract')
    for directory in portable_dirs:
        exe = directory / 'tesseract.exe'
        if exe.is_file():
            if (directory / 'tessdata' / 'rus.traineddata').is_file() and (directory / 'tessdata' / 'eng.traineddata').is_file():
                os.environ['TESSDATA_PREFIX'] = str(directory / 'tessdata')
            return str(exe)
    candidates = [os.environ.get('TESSERACT_CMD'), shutil.which('tesseract')]
    if os.name == 'nt':
        candidates.extend([
            str(Path(os.environ.get('PROGRAMFILES', 'C:/Program Files')) / 'Tesseract-OCR/tesseract.exe'),
            str(Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs/Tesseract-OCR/tesseract.exe'),
        ])
    for name in candidates:
        if name and Path(name).is_file():
            return str(name)
    raise RuntimeError('Tesseract OCR не найден. Для Portable используй сборку с каталогом tools/tesseract и языками rus+eng.')


def ocr_strings(image, lang: str = 'rus+eng') -> list[str]:
    """Tesseract is a separate OCR engine. No game hooking / file writes."""
    from PIL import ImageOps, ImageEnhance, ImageFilter
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = locate_tesseract()
    base = ImageOps.autocontrast(ImageOps.grayscale(image)).resize((image.width*3, image.height*3))
    base = ImageEnhance.Contrast(base).enhance(1.8).filter(ImageFilter.SHARPEN)
    inverse = ImageOps.invert(base)
    # White text on a dark game UI or dark text on a light background.
    candidates = []
    for prepared in (base, inverse):
        for psm in (6, 7):
            try:
                text = pytesseract.image_to_string(prepared, lang=lang,
                            config=f'--psm {psm}').strip()
            except pytesseract.TesseractError as exc:
                raise RuntimeError('Tesseract не распознаёт rus+eng: проверь установку языковых пакетов.') from exc
            if text and text not in candidates:
                candidates.append(text)
    return candidates


def item_labels(item: dict) -> list[str]:
    i18n = item.get('i18n') if isinstance(item.get('i18n'), dict) else {}
    labels = []
    for code in ('ru', 'en'):
        trans = i18n.get(code)
        if isinstance(trans, dict) and isinstance(trans.get('name'), str):
            labels.append(trans['name'])
    return labels


def _ocr_phrases(text: str):
    lines = [v.strip() for v in text.splitlines() if v.strip()]
    phrases = [text.replace('\n', ' ')] + lines
    if len(lines) > 1:
        phrases.extend(' '.join(lines[i:i+2]) for i in range(len(lines)-1))
    return [normalize_name(v) for v in phrases if len(normalize_name(v)) >= 5]


class CatalogMatchIndex:
    """Immutable, reusable in-memory lookup. No requests or game access.

    Exact names use O(1) lookup. OCR typos use an n-gram shortlist instead of
    comparing every name in the WFM catalog for every one of four slots.
    """
    def __init__(self, catalog: list[dict]):
        self.labels: list[tuple[str, dict]] = []
        self.exact: dict[str, list[int]] = defaultdict(list)
        self.unordered: dict[str, list[int]] = defaultdict(list)
        self.grams: dict[str, list[int]] = defaultdict(list)
        for entry in catalog:
            if not isinstance(entry, dict) or not isinstance(entry.get('slug'), str):
                continue
            for label in dict.fromkeys(normalize_name(v) for v in item_labels(entry)):
                if len(label) < 5:
                    continue
                pos = len(self.labels)
                self.labels.append((label, entry))
                self.exact[label].append(pos)
                self.unordered[' '.join(sorted(label.split()))].append(pos)
                for gram in _grams(label):
                    self.grams[gram].append(pos)

    def shortlist(self, phrase: str, limit: int = 160) -> list[int]:
        exact = self.exact.get(phrase)
        if exact:
            return exact
        shared = Counter()
        for gram in _grams(phrase):
            shared.update(self.grams.get(gram, ()))
        # A shortlist is intentionally conservative: unrecognized/ambiguous
        # OCR returns "check name", never a guessed sellable market item.
        return [pos for pos, count in shared.most_common(limit) if count >= 1]


def _grams(text: str) -> set[str]:
    return {text[i:i+3] for i in range(max(0, len(text)-2))}


_index_lock = threading.Lock()
_index_catalog = None
_index_value: CatalogMatchIndex | None = None


def catalog_index(catalog: list[dict]) -> CatalogMatchIndex:
    global _index_catalog, _index_value
    with _index_lock:
        if _index_catalog is not catalog or _index_value is None:
            _index_value = CatalogMatchIndex(catalog)
            _index_catalog = catalog
        return _index_value


def _match_from_item(item: dict, raw: str, score: float) -> RewardMatch:
    ru = item.get('i18n', {}).get('ru', {})
    en = item.get('i18n', {}).get('en', {})
    name = (ru.get('name') if isinstance(ru, dict) else None) or (en.get('name') if isinstance(en, dict) else None) or item['slug']
    ducats = item.get('ducats')
    if not isinstance(ducats, int) or isinstance(ducats, bool):
        ducats = None
    return RewardMatch(raw=raw, name=name, slug=item['slug'], score=round(score, 3), ducats=ducats)


def best_catalog_match(variants: list[str], catalog: list[dict]) -> RewardMatch:
    """Fail closed on disputed names, using a cached exact/fuzzy index."""
    phrases = list(dict.fromkeys(p for text in variants for p in _ocr_phrases(text)))
    if not phrases:
        return RewardMatch(raw='', problem='Не удалось прочитать название')
    index = catalog_index(catalog)
    # Exact hit still checks whether multiple distinct slugs share the name.
    exact_matches = [(phrase, index.exact[phrase]) for phrase in phrases if phrase in index.exact]
    if exact_matches:
        for phrase, positions in exact_matches:
            slugs = {index.labels[i][1]['slug'] for i in positions}
            if len(slugs) == 1:
                return _match_from_item(index.labels[positions[0]][1], phrase, 1.0)
        return RewardMatch(raw=' '.join(variants)[:120], score=1.0,
                           problem='Несколько предметов с одинаковым названием')
    # Warframe sometimes orders Russian blueprint terms differently than WFM.
    # Exact word multisets are safe even when punctuation/word order differs.
    for phrase in phrases:
        positions = index.unordered.get(' '.join(sorted(phrase.split())), [])
        slugs = {index.labels[pos][1]['slug'] for pos in positions}
        if len(slugs) == 1:
            return _match_from_item(index.labels[positions[0]][1], phrase, .999)
        if len(slugs) > 1:
            return RewardMatch(raw=' '.join(variants)[:120], score=.999,
                               problem='Несколько предметов с одинаковым набором слов')
    ranked: dict[str, tuple[float, dict, str]] = {}
    for phrase in phrases:
        for pos in index.shortlist(phrase):
            label, entry = index.labels[pos]
            score = SequenceMatcher(None, phrase, label).ratio()
            slug = entry['slug']
            if score > ranked.get(slug, (0., None, None))[0]:
                ranked[slug] = (score, entry, phrase)
    if not ranked:
        return RewardMatch(raw=' '.join(variants)[:100], problem='Нет совпадений с каталогом')
    top = sorted(ranked.values(), key=lambda r: r[0], reverse=True)
    score, item, found = top[0]
    runner = top[1][0] if len(top) > 1 else 0.
    if score < .91 or (score < .999 and score-runner < .06):
        return RewardMatch(raw=' '.join(variants)[:120], score=round(score,3),
                           problem='Распознавание неоднозначно — проверь название')
    return _match_from_item(item, found, score)

def recognize_rewards(image, catalog: list[dict], roi=DEFAULT_ROI, ocr_func=ocr_strings) -> list[RewardMatch]:
    """Four independent OCR passes. No gameplay automation, no screenshots saved."""
    return [best_catalog_match(ocr_func(crop), catalog) for crop in crop_reward_slots(image,roi)]


def ocr_strings_quick(image, lang: str = 'eng+rus', *, invert: bool = True) -> list[str]:
    """One fast local OCR pass per slot; comprehensive OCR is the fallback."""
    from PIL import ImageOps, ImageEnhance
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = locate_tesseract()
    cleaned = ImageOps.autocontrast(ImageOps.grayscale(image))
    if invert:
        cleaned = ImageOps.invert(cleaned)
    # 2x prevents expensive 3x pixel inflation on HD / 4K screenshots.
    cleaned = cleaned.resize((image.width*2, image.height*2))
    cleaned = ImageEnhance.Contrast(cleaned).enhance(1.5)
    try:
        text = pytesseract.image_to_string(cleaned, lang=lang, config='--psm 6', timeout=2.2).strip()
    except (pytesseract.TesseractError, RuntimeError) as exc:
        raise RuntimeError('OCR не ответил вовремя или отсутствуют языковые пакеты rus+eng') from exc
    return [text] if text else []


def recognize_rewards_quick(image, catalog: list[dict], roi=DEFAULT_ROI, *,
                            ocr_func=ocr_strings_quick, fallback=False) -> list[RewardMatch]:
    """Parallel, bounded OCR; never block the reward selection on exhaustive OCR.

    `fallback=True` tries one alternative contrast on unresolved slots rather
    than the former 4 extra Tesseract executions per unresolved slot.
    """
    crops = crop_reward_slots(image, roi)
    index = catalog_index(catalog)  # warm only once for each catalog object
    del index
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix='relic-ocr') as pool:
        futures = [pool.submit(ocr_func, part) for part in crops]
        texts = []
        failures = []
        for future in futures:
            try:
                texts.append(future.result())
            except Exception as exc:
                failures.append(exc)
                texts.append([])
    # Previously every OCR failure was treated as an unreadable label.
    # Report a broken Tesseract/runtime instead of hiding it behind empty cards.
    if len(failures) == len(crops):
        raise RuntimeError('OCR недоступен: ' + str(failures[0])[:160]) from failures[0]
    found = [best_catalog_match(v, catalog) for v in texts]
    if fallback and sum(bool(item.slug) for item in found) < 2:
        remaining = [i for i, item in enumerate(found) if not item.slug]
        # Only one further pass, only for missing slots. Background/network
        # price lookups are never performed in this OCR function.
        if remaining and ocr_func is ocr_strings_quick:
            with ThreadPoolExecutor(max_workers=min(2, len(remaining)), thread_name_prefix='relic-verify') as pool:
                futures = {idx: pool.submit(ocr_strings_quick, crops[idx], invert=False) for idx in remaining}
                for idx, future in futures.items():
                    try:
                        alt = best_catalog_match(future.result(), catalog)
                        if alt.slug:
                            found[idx] = alt
                    except Exception:
                        pass
    return found

def read_reward_caption_words(image) -> list[tuple[float, float, float, str]]:
    """Read the gold reward labels, not player names or menu text.

    Reward titles can have two lines. The OCR strip is bottom-anchored and
    includes both title baselines but stops above the player-name row.
    """
    from PIL import Image
    import pytesseract
    w, h = image.size
    # Captions on supplied game captures: 2-line title starts ~610px
    # from bottom; player names appear ~500px from bottom.
    left, right = round(w * .09), round(w * .91)
    top, bottom = max(0, h - 630), min(h, max(0, h - 530))
    if right - left < 200 or bottom - top < 25:
        return []
    region = image.crop((left, top, right, bottom)).convert('RGB')
    # Game reward labels are warm gold. Isolating them removes backgrounds,
    # blue/gold item art, and WHITE player names before the Tesseract pass.
    # Pure Pillow, no NumPy or network dependency. Fail closed if no text.
    prepared = Image.new('L', region.size)
    prepared.putdata([
        0 if r > 95 and g > 75 and r > g * 1.05 and g > b * 1.12 else 255
        for r, g, b in region.getdata()
    ])
    prepared = prepared.resize((prepared.width * 2, prepared.height * 2))
    pytesseract.pytesseract.tesseract_cmd = locate_tesseract()
    try:
        data = pytesseract.image_to_data(
            prepared, lang='rus+eng', config='--psm 6',
            output_type=pytesseract.Output.DICT, timeout=2.5)
    except (pytesseract.TesseractError, RuntimeError) as exc:
        raise RuntimeError('OCR подписей наград недоступен: ' + str(exc)[:140]) from exc
    words = []
    for i, text in enumerate(data.get('text', [])):
        word = str(text).strip()
        try:
            conf = float(data['conf'][i])
            x = left + (float(data['left'][i]) + float(data['width'][i]) / 2) / 2
            y = top + (float(data['top'][i]) + float(data['height'][i]) / 2) / 2
            height = float(data['height'][i]) / 2
        except (ValueError, TypeError, IndexError, KeyError):
            continue
        # Discard HUD scraps such as "le", "=f" or stray digits.
        # Genuine catalog names remain checked by best_catalog_match().
        if conf >= 40 and sum(char.isalpha() for char in word) >= 3:
            words.append((x, y, height, word))
    return words


def match_positioned_rewards(words, catalog: list[dict], image_size) -> list[RewardMatch]:
    """Group OCR tokens into four columns without assuming fixed X coordinates."""
    w, h = image_size
    if not words:
        return [RewardMatch(raw='', problem='Подписи наград не прочитаны') for _ in range(4)]
    # Warframe keeps the four reward cards close to 960 physical pixels
    # across the supplied 1240/1485/1533-wide screenshots. The former
    # 62–66%-of-screen grid splits words across adjacent rewards at 1240px.
    # Keep proportional layouts as alternatives for other UI scales.
    widths = (min(w * .9, 966), min(w * .9, w * .78),
              min(w * .9, w * .66))
    # Column offsets depend on the viewport width, NEVER its height.
    centers = (w / 2, w / 2 - 45, w / 2 + 45)
    best = None
    best_score = (-1, -1.0)
    cache = {}
    for span in widths:
        for center in centers:
            left = center - span / 2
            groups = [[] for _ in range(4)]
            for x, y, height, word in words:
                index = int((x - left) / (span / 4))
                if 0 <= index < 4:
                    groups[index].append((x, y, height, word))
            matches = []
            for group in groups:
                if not group:
                    matches.append(RewardMatch(raw='', problem='Не удалось прочитать название'))
                    continue
                rows = []
                for x, y, height, word in sorted(group, key=lambda token: (token[1], token[0])):
                    row = next((line for line in rows
                                if abs(y - line[0]) <= max(7, height * .70)), None)
                    if row is None:
                        rows.append([y, [(x, word)]])
                    else:
                        row[1].append((x, word))
                lines = [' '.join(text for _, text in sorted(row[1]))
                         for row in sorted(rows, key=lambda line: line[0])]
                candidate = '\n'.join(lines)
                if candidate not in cache:
                    cache[candidate] = best_catalog_match([candidate], catalog)
                matches.append(cache[candidate])
            n = sum(bool(match.slug) for match in matches)
            score = (n, sum(match.score for match in matches if match.slug))
            if score > best_score:
                best_score, best = score, matches
            if n == 4:
                return matches  # All four catalog-confirmed; skip redundant layouts.
    return best


def reward_caption_fallback_roi(image_size):
    """Bottom-anchored text band, unlike fixed normalized-height crop.

    The reward name lines in both supplied screenshots are approximately
    535–585 pixels above the bottom edge at their current game UI scale.
    """
    w, h = image_size
    span = min(w * .86, w * .64)
    center = h / 2 + 290 if w <= 1650 else w / 2
    left = max(0, center - span / 2)
    right = min(w, center + span / 2)
    top = max(0, h - 600)
    bottom = min(h, max(top + 15, h - 515))
    return validate_roi((left / w, top / h, right / w, bottom / h))


def reward_divider_bounds(image):
    """Find the FOUR orange horizontal dividers below the actual reward art.

    Their screen position moves with Warframe UI/window scale, unlike a fixed
    percentage of screenshot height. The row gives both caption baseline and
    four physical slot centers without reading the squad-name row.
    Returns (left, right, baseline_y) or None. No OCR or game-memory access.
    """
    w, h = image.size
    if w < 900 or h < 650:
        return None
    pixels = image.convert('RGB').load()
    x_min, x_max = round(w * .13), round(w * .87)
    best = None
    score = 0
    for y in range(round(h * .30), round(h * .50), 3):
        hits = []
        for x in range(x_min, x_max, 3):
            r, g, b = pixels[x, y]
            if r > 68 and g > 34 and r > g * 1.22 and g > b * 1.15:
                hits.append(x)
        if len(hits) * 3 < w * .35:
            continue
        left, right = hits[0], hits[-1]
        span = right - left
        if span < w * .48:
            continue
        quarters = [0, 0, 0, 0]
        for x in hits:
            quarters[min(3, int((x-left) * 4 / span))] += 1
        if min(quarters) * 3 < span * .12:
            continue
        if len(hits) > score:
            best, score = (left, right, y), len(hits)
    if best is None:
        return None
    # Decorative highlights also have the same hue; only extended horizontal
    # strokes belong to the four reward divider bars.
    y = best[2]
    runs = []
    start = None
    gap = 0
    for x in range(x_min, x_max):
        r, g, b = pixels[x, y]
        warm = r > 68 and g > 34 and r > g * 1.22 and g > b * 1.15
        if warm:
            if start is None:
                start = x
            gap = 0
        elif start is not None:
            gap += 1
            if gap > 4:
                if x-gap+1-start > max(22, w * .022):
                    runs.append((start, x-gap+1))
                start = None
    if start is not None:
        runs.append((start, x_max))
    extended = [part for part in runs if part[1]-part[0] > w * .035]
    if len(extended) < 4:
        return None
    return min(p[0] for p in extended), max(p[1] for p in extended), y


def reward_countdown_pixels(image):
    """Lightweight confirmation of a bright top-center relic countdown."""
    w, h = image.size
    if w < 900 or h < 650:
        return False
    pixels = image.convert('RGB').load()
    hits = 0
    for y in range(round(h*.02), round(h*.12), 2):
        for x in range(round(w*.47), round(w*.53), 2):
            r, g, b = pixels[x, y]
            if min(r,g,b) > 170:
                hits += 1
    return hits >= max(8, round(w*h*.000025))


def reward_slot_bounds(image_size, top: int, bottom: int, layout=None):
    """Four fixed-order cards centered on the Warframe reward row.

    Layout scales with UI height for the supported FHD (1080) and QHD (1440)
    displays. Positions never depend on OCR word order or usernames.
    """
    w, h = image_size
    if layout is not None:
        left, right = layout[:2]
    else:
        span = min(w * .84, h * 1.09)
        center = w * .475
        left = max(0, center - span / 2)
        right = min(w, center + span / 2)
    step = (right - left) / 4
    inset = max(2, round(step * .025))
    return [(round(left + step * i + inset), top,
             round(left + step * (i + 1) - inset), bottom)
            for i in range(4)]


def reward_caption_band(image):
    """Locate gold text rows ABOVE player names using 4-column consensus.

    Only a narrow band containing four horizontally aligned item labels is
    accepted; background art in one card and the later player row are excluded.
    No OCR is run over the player-name row or unrelated HUD.
    """
    w, h = image.size
    if w < 900 or h < 650:
        raise ValueError('Для автоматических наград требуется игровой экран не меньше 900x650')
    divider = reward_divider_bounds(image)
    if divider is not None:
        # Title lines are immediately above the game divider; never below it.
        y = divider[2]
        return max(0, round(y-h*.11)), max(0, round(y-h*.012))
    # The squad-name row starts below ~44% height on supported FHD/QHD.
    # Never pass that row to Tesseract even if it is rendered in gold.
    top, bottom = round(h * .265), round(h * .435)
    boxes = reward_slot_bounds((w, h), top, bottom)
    image = image.convert('RGB')
    rgb = image.load()
    step_x = max(3, round(h / 270))
    step_y = 2
    hit_rows = []
    for y in range(top, bottom, step_y):
        active = 0
        for x0, _, x1, _ in boxes:
            hits = 0
            for x in range(x0, x1, step_x):
                r, g, b = rgb[x, y]
                if r > 95 and g > 75 and r > g * 1.05 and g > b * 1.12:
                    hits += 1
            if hits >= 3:
                active += 1
        if active >= 3:
            hit_rows.append(y)
    # Two-line titles may have a narrow gap; separate the distant player row.
    groups = []
    join_gap = max(8, round(h * .014))
    for y in hit_rows:
        if not groups or y - groups[-1][-1] > join_gap:
            groups.append([y])
        else:
            groups[-1].append(y)
    groups = [group for group in groups if len(group) >= 3]
    # Prefer the first four-column text group after the artwork, never the
    # lower player labels. Fail closed if no candidate can be located.
    groups = [g for g in groups if g[0] >= round(h * .29)]
    if not groups:
        return None
    group = groups[0]
    pad = round(h * .012)
    y0 = max(top, group[0] - pad)
    y1 = min(bottom, group[-1] + pad)
    # Protect against accidental vertically stretched background decorations.
    if y1 - y0 > round(h * .095):
        return None
    return y0, y1


def read_reward_slot(image):
    """OCR just one gold title strip, never art, HUD or player names."""
    from PIL import Image
    import pytesseract
    source = image.convert('RGB')
    prepared = Image.new('L', source.size)
    prepared.putdata([
        0 if r > 95 and g > 75 and r > g * 1.05 and g > b * 1.12 else 255
        for r, g, b in source.getdata()
    ])
    prepared = prepared.resize((prepared.width * 2, prepared.height * 2))
    pytesseract.pytesseract.tesseract_cmd = locate_tesseract()
    try:
        value = pytesseract.image_to_string(
            prepared, lang='rus+eng', config='--psm 6', timeout=2.8)
    except (pytesseract.TesseractError, RuntimeError) as exc:
        raise RuntimeError('OCR награды недоступен') from exc
    # Keep separate lines: OCR sometimes sees a decorative character above
    # the genuine two-line title. The matcher tries adjacent title lines too.
    return '\n'.join(line.strip() for line in value.splitlines() if line.strip())


def recognize_reward_slots(image, catalog, *, slot_reader=read_reward_slot):
    """One bounded OCR crop per position. A failed slot cannot shift its neighbor."""
    divider = reward_divider_bounds(image)
    band = reward_caption_band(image)
    if band is None:
        # Safe fallback INSIDE the title row, never the lower squad-name row.
        # This covers UI palettes with weak gold text without widening to HUD.
        height = image.size[1]
        band = (round(height * .335), round(height * .418))
    crops = [image.crop(bounds) for bounds in reward_slot_bounds(image.size, *band, layout=divider)]
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix='relic-slot') as pool:
        futures = [pool.submit(slot_reader, crop) for crop in crops]
        texts = []
        failed = 0
        for future in futures:
            try:
                texts.append(future.result())
            except Exception:
                failed += 1
                texts.append('')
    if failed == 4:
        raise RuntimeError('OCR недоступен для всех четырёх наград')
    results = []
    for raw in texts:
        match = best_catalog_match([raw], catalog) if raw else RewardMatch(raw='')
        if not match.slug:
            # Unknown player names must never appear as reward titles.
            # A non-market blueprint label may still be useful when clearly
            # marked as such; the market price remains unresolved.
            results.append(RewardMatch(raw='',
                                       problem='Нет совпадений с каталогом' if raw else 'Не распознано'))
        else:
            results.append(match)
    return results


def recognize_rewards_adaptive(image, catalog: list[dict], roi=DEFAULT_ROI, *,
                               word_reader=None, allow_fallback=True):
    """Automatic four-slot OCR; optional old positioned reader for test fixtures.

    Explicitly customized ROI retains the manual behavior. Neither automatic
    branch ever scans or falls back to the player-name row.
    """
    region = validate_roi(roi)
    if region != DEFAULT_ROI:
        return recognize_rewards_quick(image, catalog, region, fallback=True)
    if word_reader is not None:
        return match_positioned_rewards(word_reader(image), catalog, image.size)
    return recognize_reward_slots(image, catalog)
