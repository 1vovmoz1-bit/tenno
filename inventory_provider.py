"""Inventory import via Sainan/warframe-api-helper (used by WFHelper).

No custom process-memory scanner, secret parsing, server API requests, token
logging, or saved inventory snapshots. Explicit, user-initiated helper execution
in an isolated temporary directory; generated JSON and legacy cache are cleaned.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
from urllib.parse import urlparse
from typing import Callable

from core import Snapshot, snapshot_from_root, possible_inventory_preview, verified_inventory_shape
from riven_instances import extract_rivens
from features.sessions_events.stock_changes import suit_proofs

MAX_JSON_BYTES = 64 * 1024 * 1024
HELPER_FILENAME = 'warframe-api-helper.exe'
OFFICIAL_RELEASES = 'https://github.com/Sainan/warframe-api-helper/releases/latest'
OFFICIAL_DOWNLOAD = OFFICIAL_RELEASES + '/download/' + HELPER_FILENAME
MAX_HELPER_BYTES = 80 * 1024 * 1024
# SHA-256 published by GitHub for Sainan/warframe-api-helper 1.1.3 and 1.1.2, Windows asset.
# Pin identity only. A matching file is not proof of game-policy compatibility.
HELPER_DIGEST = '13f7a525fc1b476d261ef779c95b3a0d9e645950fffd0fbba904313bcfc24e95'


def verify_helper(exe):
    try:
        if exe.stat().st_size <= MAX_HELPER_BYTES:
            with exe.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() in (HELPER_DIGEST, '549814f2a13f6f0754fdf25a8611ba05a897ce45b66802c641a9982ae99e28fc'):
                    return
    except OSError:
        pass
    raise InventorySourceError('Не подтверждена версия helper 1.1.2 или 1.1.3. Запуск отменён. Импортируй JSON инвентаря.')


class InventorySourceError(RuntimeError):
    pass


# Upstream main.cpp (1.1.2 and 1.1.3). No helper output is safe to log.
HELPER_ERRORS = {
    1: 'Helper не нашёл игру.',
    2: 'Helper не смог открыть процесс игры.',
    3: 'Helper не получил данные авторизации сессии. Запрос инвентаря не отправлен.',
    5: 'Не удалось выполнить запрос инвентаря.',
    6: 'Helper получил некорректный ответ на запрос инвентаря.',
}


class InventoryNotReadyError(InventorySourceError):
    """The helper could not obtain session authorization before the request."""
    pass


def _extract_root(value: object) -> dict:
    """Unwrap known inventory envelopes, without exposing account fields."""
    for _ in range(4):
        if not isinstance(value, dict):
            break
        if verified_inventory_shape(value) or possible_inventory_preview(value):
            return value
        for key in ('InventoryJson', 'InventoryJSON', 'inventoryJson', 'Inventory'):
            nested = value.get(key)
            if isinstance(nested, (dict, str)):
                if isinstance(nested, str):
                    try:
                        nested = json.loads(nested)
                    except (ValueError, TypeError):
                        continue
                if isinstance(nested, dict):
                    value = nested
                    break
        else:
            break
    raise InventorySourceError('Ответ не содержит подтверждённой структуры инвентаря. Продажи не разрешены.')


def load_inventory_file(path: str | os.PathLike, *, require_verified: bool = False) -> Snapshot:
    """Parse a local helper export, retaining only sanitized trade data in RAM."""
    p = Path(path)
    try:
        if not p.is_file() or not 0 < p.stat().st_size <= MAX_JSON_BYTES:
            raise InventorySourceError('Файл inventory.json пустой или слишком большой.')
        raw = p.read_bytes()
    except OSError as exc:
        raise InventorySourceError('Невозможно прочитать inventory.json.') from exc
    try:
        decoded = json.loads(raw.decode('utf-8-sig'))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise InventorySourceError('Файл inventory.json не содержит корректный JSON.') from exc
    root = _extract_root(decoded)
    complete = verified_inventory_shape(root) is not None
    if require_verified and not complete:
        raise InventorySourceError('Неполный снимок helper. Инвентарь не обновлён.')
    if complete:
        # A manual import must meet the same row contract as a helper sync before
        # replacing the last verified stock. Individual Upgrades need no ItemCount.
        for section in ('MiscItems', 'Recipes', 'RawUpgrades', 'Upgrades'):
            for row in root[section]:
                ref = row.get('ItemType')
                count = row.get('ItemCount', 1 if section == 'Upgrades' else None)
                if (not isinstance(ref, str) or not ref.startswith('/Lotus/')
                        or not 7 < len(ref) <= 512 or not ref[7:].strip()
                        or type(count) is not int
                        or not 0 <= count <= 10**9):
                    raise InventorySourceError('Некорректная запись в снимке helper. Инвентарь не обновлён.')
    try:
        sn = snapshot_from_root(root, require_complete=complete)
    except (ValueError, TypeError, AttributeError) as exc:
        raise InventorySourceError('Не удалось разобрать поля инвентаря.') from exc
    sn.verified_for_trading = complete
    if complete:
        sn.rivens = extract_rivens(root)
        sn.loot_suit_proofs = suit_proofs(root)
    return sn


def configured_helper(path: str | os.PathLike | None, *, bundled: Path | None = None) -> Path | None:
    """Only explicit or own tools/ helper locations. Never execute a random PATH match."""
    candidates = [Path(path).expanduser()] if path else []
    if bundled:
        candidates.append(Path(bundled) / 'tools' / HELPER_FILENAME)
    candidates.append(helper_install_folder() / HELPER_FILENAME)
    for candidate in candidates:
        if candidate.is_file() and candidate.name.lower() == HELPER_FILENAME:
            return candidate.resolve()
    return None


def helper_install_folder() -> Path:
    """The persistent tools directory; never install into a build/dist directory."""
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'TennoTrade' / 'tools'


def ensure_helper(path: str | os.PathLike | None = None, *, bundled: Path | None = None,
                  progress: Callable[[str], None] | None = None) -> Path:
    """Find a known helper, or download it as part of a user-clicked sync."""
    helper = configured_helper(path, bundled=bundled)
    if helper is not None:
        return helper
    progress = progress or (lambda msg: None)
    progress('Helper не найден · устанавливаю с GitHub…')
    return install_official_helper(helper_install_folder(), progress=progress)


def install_official_helper(target_dir: str | os.PathLike, *,
                            progress: Callable[[str], None] | None = None) -> Path:
    """Install upstream EXE after an explicit sync/reinstall click (never at startup).

    GitHub HTTPS redirect is checked for a recognized GitHub release-asset host.
    No binary is bundled with TENNO TRADE. A downloaded helper is an external
    program; users should assess third-party software rules before running it.
    """
    progress = progress or (lambda message: None)
    dest = Path(target_dir).expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    temp = dest / (HELPER_FILENAME + '.download')
    final = dest / HELPER_FILENAME
    try:
        progress('Скачиваю официальный helper с GitHub…')
        request = urllib.request.Request(OFFICIAL_DOWNLOAD, headers={
            'User-Agent': 'TENNO-TRADE/0.5.1', 'Accept': 'application/octet-stream'})
        try:
            with urllib.request.urlopen(request, timeout=35) as stream:
                endpoint = urlparse(stream.geturl())
                host = (endpoint.hostname or '').lower()
                if (endpoint.scheme != 'https' or
                        not (host == 'github.com' or host.endswith('.githubusercontent.com'))):
                    raise InventorySourceError('Неожиданный сервер загрузки helper.')
                size = 0
                with temp.open('wb') as out:
                    while True:
                        chunk = stream.read(1024 * 1024)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > MAX_HELPER_BYTES:
                            raise InventorySourceError('Файл helper неожиданно большой.')
                        out.write(chunk)
        except (OSError, TimeoutError) as exc:
            raise InventorySourceError('Не удалось скачать helper с GitHub.') from exc
        with temp.open('rb') as check:
            signature = check.read(2)
        if temp.stat().st_size < 20_000 or signature != b'MZ':
            raise InventorySourceError('GitHub вернул неисполняемый файл helper.')
        verify_helper(temp)
        temp.replace(final)
        progress('Helper установлен · получаю инвентарь…')
        return final
    finally:
        temp.unlink(missing_ok=True)


def acquire_with_helper(helper: str | os.PathLike, *,
                        progress: Callable[[str], None] | None = None,
                        cancel=None, timeout: float = 120.0) -> Snapshot:
    """Run an already chosen helper once; do not capture its auth-bearing output.

    Upstream helper pauses for a keystroke on Windows. Reading inventory.json
    while the helper is alive avoids waiting for that prompt. Terminate after
    successful read, timeout or user cancellation, then clean temporary files.
    """
    if sys.platform != 'win32':
        raise InventorySourceError('Автоматический запуск helper поддерживается на Windows.')
    exe = Path(helper).expanduser().resolve()
    if not exe.is_file() or exe.name.lower() != HELPER_FILENAME:
        raise InventorySourceError('Выбери исполняемый файл warframe-api-helper.exe.')
    verify_helper(exe)
    progress = progress or (lambda message: None)
    with tempfile.TemporaryDirectory(prefix='tenno_trade_helper_') as tmp:
        folder = Path(tmp)
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        try:
            proc = subprocess.Popen([str(exe)], cwd=folder,
                                    stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL,
                                    creationflags=flags)
        except OSError as exc:
            raise InventorySourceError('Не удалось запустить warframe-api-helper.') from exc
        try:
            progress('Получаю инвентарь через helper…')
            end = time.monotonic() + timeout
            file = folder / 'inventory.json'
            last_problem = None
            while time.monotonic() < end:
                if cancel is not None and cancel.is_set():
                    raise InventorySourceError('Получение инвентаря отменено.')
                code = proc.poll()
                if code not in (None, 0):
                    error = InventoryNotReadyError if code == 3 else InventorySourceError
                    reason = HELPER_ERRORS.get(code, 'Helper завершился с ошибкой.')
                    raise error(f'{reason} Инвентарь не обновлён (код helper: {code}).')
                if file.is_file():
                    try:
                        sn = load_inventory_file(file, require_verified=True)
                    except InventorySourceError as exc:
                        # The output file may still be in the middle of a write.
                        last_problem = exc
                    else:
                        if not sn.verified_for_trading:
                            raise InventorySourceError('Неполный снимок helper. Инвентарь не обновлён.')
                        progress('Инвентарь получен. Проверяю предметы…')
                        return sn
                if code == 0:
                    if last_problem:
                        raise last_problem
                    raise InventorySourceError('Helper завершился без inventory.json (код 0).')
                time.sleep(.2)
            if last_problem:
                raise last_problem
            raise InventorySourceError(f'Helper не завершил получение инвентаря за {timeout:g} секунд.')
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
            # TemporaryDirectory removes both inventory.json and lastData.dat.
