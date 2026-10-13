"""Incremental PyInstaller engine cache (local and across V4 ZIP folders).

Fingerprint only engine sources and Python/build-tool versions. Windows build
scripts, Svelte, Electron and tests do NOT invalidate the Python executable.
Usage: python backend_build_cache.py check|record
"""
from __future__ import annotations
import hashlib
import importlib.metadata
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
ENGINE_FOLDER = ROOT / 'electron_ui' / 'backend_dist' / 'tenno_engine'
ENGINE = ENGINE_FOLDER / 'tenno_engine.exe'
STAMP = ROOT / 'electron_ui' / '_pybuild' / '.tenno_engine_sha256'
BUILD_OPTIONS = ('--onedir --hidden-import websocket --hidden-import winotify '
                 '--hidden-import pytesseract --collect-submodules PIL '
                 '--exclude-module tkinter --exclude-module PIL.ImageTk')


def fingerprint(root: Path = ROOT) -> str:
    digest = hashlib.sha256(BUILD_OPTIONS.encode())
    digest.update(f'python-{sys.version_info.major}.{sys.version_info.minor}'.encode('ascii'))
    try:
        digest.update(('pyinstaller-' + importlib.metadata.version('pyinstaller')).encode('ascii'))
    except importlib.metadata.PackageNotFoundError:
        digest.update(b'pyinstaller-unavailable')
    for path in sorted((p for p in root.glob('*.py')
                        if not p.name.startswith(('test_', 'build_'))
                        and p.name not in ('backend_build_cache.py', 'frontend_build_cache.py')),
                       key=lambda p: p.name):
        digest.update(path.name.encode('utf-8'))
        digest.update(path.read_bytes())
    req = root / 'requirements.txt'
    if req.is_file():
        digest.update(req.name.encode('utf-8'))
        digest.update(req.read_bytes())
    return digest.hexdigest()


def cache_root() -> Path:
    base = Path(os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache')
    return base / 'TennoTrade' / 'build_cache' / 'python_engine'


def is_current(root: Path = ROOT) -> bool:
    exe = root / 'electron_ui' / 'backend_dist' / 'tenno_engine' / 'tenno_engine.exe'
    stamp = root / 'electron_ui' / '_pybuild' / '.tenno_engine_sha256'
    try:
        return exe.is_file() and exe.stat().st_size > 0 and stamp.read_text(encoding='ascii').strip() == fingerprint(root)
    except (OSError, UnicodeError):
        return False


def restore(root: Path = ROOT, *, global_cache: Path | None = None) -> bool:
    """Restore only an engine built from the same source and toolchain."""
    key=fingerprint(root)
    source=(global_cache or cache_root()) / key / 'tenno_engine'
    if not (source / 'tenno_engine.exe').is_file():
        return False
    target=root / 'electron_ui' / 'backend_dist' / 'tenno_engine'
    stamp=root / 'electron_ui' / '_pybuild' / '.tenno_engine_sha256'
    try:
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target)
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(key, encoding='ascii')
        if is_current(root):
            print('Restored cached Python engine from a previous TENNO TRADE build.')
            return True
    except OSError:
        pass
    return False


def record(root: Path = ROOT, *, global_cache: Path | None = None) -> bool:
    engine=root / 'electron_ui' / 'backend_dist' / 'tenno_engine'
    if not (engine / 'tenno_engine.exe').is_file():
        return False
    key=fingerprint(root)
    stamp=root / 'electron_ui' / '_pybuild' / '.tenno_engine_sha256'
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(key, encoding='ascii')
    destination=(global_cache or cache_root()) / key
    try:
        if not (destination / 'tenno_engine' / 'tenno_engine.exe').is_file():
            destination.parent.mkdir(parents=True, exist_ok=True)
            temp=destination.with_name(destination.name + '.' + str(os.getpid()) + '.pending')
            if temp.exists():
                shutil.rmtree(temp)
            temp.mkdir(parents=True)
            shutil.copytree(engine,temp / 'tenno_engine')
            try:
                temp.rename(destination)
            except FileExistsError:
                shutil.rmtree(temp)
    except OSError:
        # A read-only/full global cache must not cause a correctly built EXE
        # to be reported as a failed build.
        print('Optional shared engine cache could not be written; local build is fine.')
    return True


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ('check', 'record'):
        print('Usage: python backend_build_cache.py check|record')
        return 2
    if argv[1] == 'check':
        return 0 if is_current() or restore() else 1
    if not record():
        print('Python engine EXE is missing: cannot mark build as complete.')
        return 1
    print('Python engine build cache updated.')
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv))
