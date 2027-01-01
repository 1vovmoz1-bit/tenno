"""Read-only screen OCR for relic rewards.

This module never opens game files, processes, memory, network sockets used by the
client, or sends any input to the game. It only accepts a PIL image and a PUBLIC
market catalog. Any low-confidence result stays unresolved.
"""
from __future__ import annotations

from dataclasses import dataclass
from categories import REQUIEM_PREFIX
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterable
import os
import re
import shutil
import subprocess
from functools import lru_cache
from contextlib import contextmanager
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

# Each Tesseract child loads both language models and owns its OCR buffers.
# Four independent slots used to launch four children even on a nearly full
# machine. Keep that fast path only with substantial available RAM/CPU.
# Slot readers already run in parallel. Avoid nested OpenMP pools in each
# Tesseract process and respect an explicit host/CI override.
os.environ.setdefault('OMP_THREAD_LIMIT', '1')
_OCR_GIB = 1024 ** 3
_ocr_capacity = threading.Condition()
_ocr_active = 0


def ocr_worker_limit():
    """2 with memory/CPU pressure (or unknown headroom); otherwise up to 4.

    TENNO_OCR_WORKERS=2 pins the low-memory mode; =4 explicitly prefers latency.
    Invalid/unset values use automatic selection. Never exceed four processes.
    """
    override = os.environ.get('TENNO_OCR_WORKERS')
    if override in ('2', '4'):
        return int(override)
    try:
        import psutil
        memory = psutil.virtual_memory()
        if (os.cpu_count() or 0) >= 8 and memory.available >= max(8 * _OCR_GIB, memory.total // 4):
            return 4
    except Exception:
        pass  # Unknown headroom is a reason to use the smaller budget.
    return 2


@contextmanager
def ocr_process_slot():
    """Shared process admission, including guards and overlapping monitors.

    The permit wraps only the subprocess call, not the capture/session locks or
    matching logic. The next admission rechecks headroom; a running OCR child
    is never interrupted just because memory falls below the threshold.
    """
    global _ocr_active
    with _ocr_capacity:
        while _ocr_active >= ocr_worker_limit():
            _ocr_capacity.wait()
        _ocr_active += 1
    try:
        yield
    finally:
        with _ocr_capacity:
            _ocr_active -= 1
            _ocr_capacity.notify_all()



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
            # The bundled executable and both language models form one runtime.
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
    raise RuntimeError('Tesseract OCR не найден. Установи Tesseract с языками rus и eng или укажи путь к нему в TESSERACT_CMD.')


@lru_cache(maxsize=4)
def _check_models(executable, tessdata):
    # Tesseract can exit successfully with rus+eng even when one model fails
    # to load. Initialize each separately on a tiny in-memory PGM.
    options = dict(capture_output=True, timeout=4,
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    image = b'P5\n64 32\n255\n' + b'\xff' * (64 * 32)
    for lang in ('rus', 'eng'):
        args = [executable, 'stdin', 'stdout', '-l', lang, '--psm', '6']
        if tessdata:
            args.extend(['--tessdata-dir', tessdata])
        try:
            with ocr_process_slot():
                result = subprocess.run(args, input=image, **options)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError('Не удалось запустить Tesseract OCR') from exc
        if result.returncode:
            raise RuntimeError(f'Tesseract не загружает модель {lang}. Проверь {lang}.traineddata.')
    return executable


def verify_ocr_runtime():
    executable = locate_tesseract()
    try:
        # Import the Python wrapper when enabling the monitor, not during the
        # first timed reward screen. This also catches incomplete packages.
        import pytesseract
    except ImportError as exc:
        raise RuntimeError('В движке отсутствует модуль pytesseract') from exc
    pytesseract.pytesseract.tesseract_cmd = executable
    return _check_models(executable, os.environ.get('TESSDATA_PREFIX', ''))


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
                with ocr_process_slot():
                    text = pytesseract.image_to_string(prepared, lang=lang,
                                config=f'--psm {psm}', timeout=10).strip()
            except pytesseract.TesseractError as exc:
                raise RuntimeError('Tesseract не распознаёт rus+eng: проверь установку языковых пакетов.') from exc
            except RuntimeError as exc:
                raise RuntimeError('OCR не ответил вовремя') from exc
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
        self.short_requiem = defaultdict(dict)
        for entry in catalog:
            if not isinstance(entry, dict) or not isinstance(entry.get('slug'), str):
                continue
            for label in dict.fromkeys(normalize_name(v) for v in item_labels(entry)):
                if len(label) < 5:
                    ref = str(entry.get('gameRef') or '').lower()
                    if len(label) >= 3 and ref.startswith(REQUIEM_PREFIX) and ref.endswith('mod'):
                        self.short_requiem[label][entry['slug']] = entry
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
        with ocr_process_slot():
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
        with ocr_process_slot():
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


def reward_countdown_box(image_size):
    """Client-relative bounds of the exact existing countdown pixel samples."""
    w, h = image_size
    if w < 900 or h < 650:
        return None
    return round(w*.47), round(h*.02), round(w*.53), round(h*.12)


def reward_observation_box(image_size):
    """Bound the countdown, divider scan/probes and caption ink samples.

    No resizing: all coordinates and thresholds remain in full-client pixels,
    including the margins used by the thin-divider test.
    """
    w, h = image_size
    timer = reward_countdown_box(image_size)
    if timer is None:
        return None
    thin = max(5, round(h*.012))
    return round(w*.065), timer[1], min(w, round(w*.935)+3), min(h, round(h*.525)+thin+1)


def reward_frame_coordinates(image):
    """Return full client dimensions and local crop offset for guard-only frames."""
    w, h = image.size
    info = getattr(image, 'info', {})
    region = info.get('warframe_roi')
    if region is None:
        return w, h, 0, 0
    left, top, right, bottom = region
    client = info['warframe_client']
    cw, ch = client['width'], client['height']
    if (w != right-left or h != bottom-top or
            not (0 <= left < right <= cw and 0 <= top < bottom <= ch)):
        raise ValueError('Некорректная область игрового окна')
    return cw, ch, left, top


def _includes_box(image, box, left, top):
    return (left <= box[0] and top <= box[1] and
            box[2] <= left+image.width and box[3] <= top+image.height)


def reward_divider_bounds(image):
    """Measure 1–4 similarly sized, thin divider bars in a centered row.

    Return the span and baseline for older callers, plus each physical bar.
    Narrow gaps between actual players are preserved even when OCR misses.
    """
    w, h, dx, dy = reward_frame_coordinates(image)
    box = reward_observation_box((w, h))
    if box is None or not _includes_box(image, box, dx, dy):
        return None
    rgb = image if image.mode == 'RGB' else image.convert('RGB')
    pixels = rgb.load()
    left, right = round(w * .065), round(w * .935)
    step = 2 if w < 1700 else 3
    minimum = max(60, w * .066)
    maximum = min(w * .275, h * .49)
    thin = max(5, round(h * .012))
    best = None
    best_score = (0, 0)
    for y in range(round(h * .285), round(h * .525), 2):
        bits = bytearray()
        for x in range(left, right, step):
            r, g, b = pixels[x-dx, y-dy]
            bits.append(r > 68 and g > 34 and r > g * 1.22 and g > b * 1.15)
        spans = []
        for hit in re.finditer(b'\x01+', bits):
            x0, x1 = left + hit.start() * step, left + hit.end() * step
            if minimum <= x1-x0 <= maximum:
                spans.append((x0, x1))
        if not 1 <= len(spans) <= 4:
            continue
        widths = [v-u for u, v in spans]
        if max(widths) > min(widths) * 1.23:
            continue
        if abs((spans[0][0]+spans[-1][1])/2 - w/2) > w * .082:
            continue
        if any(c-b > min(widths) * .22 for (_, b), (c, _) in zip(spans, spans[1:])):
            continue
        # Reject solid panels/art: each measured bar must have clear space
        # above and below at multiple sample points along its own length.
        def warm(x, sy):
            r, g, b = pixels[x-dx, sy-dy]
            return r > 68 and g > 34 and r > g*1.22 and g > b*1.15
        if any(sum(warm(round(u+(v-u)*f), sy)
                   for f in (.2, .5, .8) for sy in (y-thin, y+thin)) > 2
               for u, v in spans):
            continue
        score = (len(spans), sum(widths))
        if score > best_score:
            best_score = score
            best = (spans[0][0], spans[-1][1], y, tuple(spans))
    return best


def reward_countdown_pixels(image):
    """Lightweight confirmation of a bright top-center relic countdown."""
    w, h, dx, dy = reward_frame_coordinates(image)
    box = reward_countdown_box((w, h))
    if box is None or not _includes_box(image, box, dx, dy):
        return False
    # ImageGrab returns RGB. Convert just the sampled area on alternate image
    # formats rather than duplicating a complete RGBA frame.
    cropped = image.crop((box[0]-dx, box[1]-dy, box[2]-dx, box[3]-dy)).convert('RGB') if image.mode != 'RGB' else None
    pixels = (cropped if cropped is not None else image).load()
    ox, oy = box[:2] if cropped is not None else (dx, dy)
    hits = 0
    for y in range(box[1], box[3], 2):
        for x in range(box[0], box[2], 2):
            r, g, b = pixels[x-ox, y-oy]
            if min(r,g,b) > 170:
                hits += 1
    return hits >= max(8, round(w*h*.000025))


def reward_slot_bounds(image_size, top: int, bottom: int, layout=None):
    """Four fixed-order cards centered on the Warframe reward row.

    Layout scales with UI height for the supported FHD (1080) and QHD (1440)
    displays. Positions never depend on OCR word order or usernames.
    """
    w, h = image_size
    if layout is not None and len(layout) > 3:
        return [(left + 2, top, right - 2, bottom) for left, right in layout[3]]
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


def reward_caption_band(image, *, divider=None):
    """Locate gold text rows ABOVE player names using 4-column consensus.

    Only a narrow band containing four horizontally aligned item labels is
    accepted; background art in one card and the later player row are excluded.
    No OCR is run over the player-name row or unrelated HUD.
    """
    w, h = image.size
    if w < 900 or h < 650:
        raise ValueError('Для автоматических наград требуется игровой экран не меньше 900x650')
    if divider is None:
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
    from PIL import ImageOps
    ink = ImageOps.invert(prepared).getbbox()
    if ink is None:
        return ''
    prepared = ImageOps.expand(prepared.crop(ink), border=5, fill=255)
    # Bilinear edges keep bilingual Tesseract from misreading Cyrillic
    # glyphs as Latin on the binary title mask (e.g. Сома → Coma).
    prepared = prepared.resize((prepared.width * 2, prepared.height * 2), Image.Resampling.BILINEAR)
    pytesseract.pytesseract.tesseract_cmd = locate_tesseract()
    try:
        # Russian-first can render the English word Prime as Cyrillic Рите
        # even at 96% confidence. Keep both models, with English first.
        with ocr_process_slot():
            words = pytesseract.image_to_data(
                prepared, lang='eng+rus', config='--psm 6', timeout=2.8,
                output_type=pytesseract.Output.DICT)
    except (pytesseract.TesseractError, RuntimeError) as exc:
        raise RuntimeError('OCR награды недоступен') from exc
    lines = defaultdict(list)
    confidence = []
    for i, token in enumerate(words['text']):
        if token.strip():
            key = tuple(words[field][i] for field in ('block_num', 'par_num', 'line_num'))
            lines[key].append(token.strip())
            confidence.append(float(words['conf'][i]))
    value = '\n'.join(' '.join(line) for line in lines.values())
    if len(normalize_name(value)) < 5 and (not confidence or min(confidence) < 85):
        return ''
    return value


def recognize_reward_slots(image, catalog, *, slot_reader=read_reward_slot, divider=None, roi=DEFAULT_ROI):
    """One bounded OCR crop per position. A failed slot cannot shift its neighbor."""
    if divider is None:
        divider = reward_divider_bounds(image)
    band = reward_caption_band(image, divider=divider)
    if divider is not None and tuple(roi) != DEFAULT_ROI:
        # Respect vertical calibration but never pass the player row to OCR.
        y0, y1 = round(roi[1]*image.height), min(divider[2]-2, round(roi[3]*image.height))
        if y1-y0 >= 10:
            band = (y0, y1)
    if band is None:
        # Safe fallback INSIDE the title row, never the lower squad-name row.
        # This covers UI palettes with weak gold text without widening to HUD.
        height = image.size[1]
        band = (round(height * .335), round(height * .418))
    crops = [image.crop(bounds) for bounds in reward_slot_bounds(image.size, *band, layout=divider)]
    with ThreadPoolExecutor(max_workers=min(len(crops), ocr_worker_limit()), thread_name_prefix='relic-slot') as pool:
        futures = [pool.submit(slot_reader, crop) for crop in crops]
        texts = []
        failed = 0
        for future in futures:
            try:
                texts.append(future.result())
            except Exception:
                failed += 1
                texts.append('')
    if failed == len(crops):
        raise RuntimeError('OCR недоступен для всех обнаруженных наград')
    results = []
    for raw in texts:
        label = normalize_name(raw)
        match = best_catalog_match([raw], catalog) if label else RewardMatch(raw='')
        if 3 <= len(label) < 5:
            exact = catalog_index(catalog).short_requiem.get(label, {})
            if len(exact) == 1:
                match = _match_from_item(next(iter(exact.values())), label, 1.0)
        if not match.slug and label in {
                'forma blueprint', 'чертеж формы', 'форма чертеж', 'чертеж форма'}:
            # This exact localized reward has no tradable item. Keep a
            # canonical title, never free-form OCR or a fabricated slug.
            results.append(RewardMatch(raw='', name='Чертёж Формы', problem='Нет рынка'))
        elif not match.slug:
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
