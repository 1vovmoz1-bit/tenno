"""Incremental Vite build cache for TENNO TRADE.

Only files that affect the Svelte renderer are fingerprinted. Electron's main
process, WebView2, Python and Windows build scripts do not invalidate the UI.
Usage: python frontend_build_cache.py check|record
"""
from __future__ import annotations
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
UI = ROOT / 'electron_ui'
STAMP = UI / '_ui_build' / '.tenno_vite_sha256'


def input_files(root: Path = ROOT) -> list[Path]:
    ui = root / 'electron_ui'
    files = [ui / name for name in ('index.html', 'game-guide.html', 'vite.config.js', 'package.json', 'package-lock.json')
             if (ui / name).is_file()]
    for dirname in ('src', 'public'):
        directory = ui / dirname
        if directory.is_dir():
            files.extend(p for p in directory.rglob('*') if p.is_file())
    return sorted(files, key=lambda p: p.relative_to(ui).as_posix())


def fingerprint(root: Path = ROOT) -> str:
    digest = hashlib.sha256(b'tenno-vite-v1\0')
    ui = root / 'electron_ui'
    for p in input_files(root):
        digest.update(p.relative_to(ui).as_posix().encode('utf-8'))
        digest.update(b'\0')
        digest.update(p.read_bytes())
        digest.update(b'\0')
    return digest.hexdigest()


def renderer_outputs_exist(ui: Path) -> bool:
    return (ui / 'dist' / 'index.html').is_file() and (
        not (ui / 'game-guide.html').is_file() or (ui / 'dist' / 'game-guide.html').is_file())


def is_current(root: Path = ROOT) -> bool:
    ui = root / 'electron_ui'
    try:
        return (renderer_outputs_exist(ui)
                and (ui / '_ui_build' / '.tenno_vite_sha256').read_text(encoding='ascii').strip() == fingerprint(root))
    except (OSError, UnicodeError):
        return False


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ('check', 'record'):
        print('Usage: python frontend_build_cache.py check|record')
        return 2
    if argv[1] == 'check':
        return 0 if is_current() else 1
    if not renderer_outputs_exist(UI):
        print('Vite renderer output missing: cannot record a successful build.')
        return 1
    STAMP.parent.mkdir(parents=True, exist_ok=True)
    STAMP.write_text(fingerprint(), encoding='ascii')
    print('Frontend build cache updated.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
