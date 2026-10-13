"""Stage a self-contained Windows Tesseract OCR runtime next to tenno_engine.exe.

The source directory is only used on the BUILD computer. It is copied into
resources/tenno_engine/tools/tesseract by electron-builder; the user's PC
needs neither Tesseract nor Python installed separately.
"""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import shutil
import urllib.request

# Official Tesseract OCR project language-model mirror (Apache-2.0).
LANG_BASE = 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/'
MIN_EXE_BYTES = 100_000
MIN_MODEL_BYTES = 100_000

class OcrBundleError(RuntimeError):
    pass


def locate_source(explicit: str | Path | None = None) -> Path:
    choices = ([Path(explicit)] if explicit else [])
    if os.environ.get('TENNO_TESSERACT_DIR'):
        choices.append(Path(os.environ['TENNO_TESSERACT_DIR']))
    choices.extend([Path(os.environ.get('PROGRAMFILES', 'C:/Program Files')) / 'Tesseract-OCR',
                    Path(os.environ.get('PROGRAMFILES(X86)', 'C:/Program Files (x86)')) / 'Tesseract-OCR'])
    found = shutil.which('tesseract')
    if found:
        choices.append(Path(found).resolve().parent)
    for path in choices:
        if (path / 'tesseract.exe').is_file():
            return path
    raise OcrBundleError('Windows Tesseract OCR не найден на машине СБОРКИ. '
                         'Установи через choco install tesseract или задай TENNO_TESSERACT_DIR.')


def valid_payload(target: Path) -> bool:
    exe = target / 'tesseract.exe'
    if not exe.is_file() or exe.stat().st_size < MIN_EXE_BYTES:
        return False
    try:
        with exe.open('rb') as stream:
            if stream.read(2) != b'MZ':
                return False
    except OSError:
        return False
    return all((target/'tessdata'/f'{code}.traineddata').is_file() and
               (target/'tessdata'/f'{code}.traineddata').stat().st_size > MIN_MODEL_BYTES
               for code in ('rus','eng'))


def _model(source: Path, dest: Path, code: str, *, allow_network: bool) -> None:
    existing = source / 'tessdata' / (code + '.traineddata')
    if existing.is_file() and existing.stat().st_size > MIN_MODEL_BYTES:
        shutil.copy2(existing, dest)
        return
    if not allow_network:
        raise OcrBundleError(f'Нет {code}.traineddata в Tesseract: {existing}')
    url = LANG_BASE + code + '.traineddata'
    partial = dest.with_suffix('.partial')
    try:
        request = urllib.request.Request(url, headers={'User-Agent':'TennoTrade-Windows-Packager/0.6.5'})
        with urllib.request.urlopen(request, timeout=75) as incoming, partial.open('wb') as out:
            shutil.copyfileobj(incoming,out)
        if partial.stat().st_size <= MIN_MODEL_BYTES:
            raise OcrBundleError('Слишком маленький или пустой файл OCR: '+url)
        partial.replace(dest)
    except Exception as exc:
        raise OcrBundleError(f'Не удалось загрузить OCR-модель {code} из {url}: {exc}') from exc
    finally:
        partial.unlink(missing_ok=True)


def stage(engine_dir: Path, *, source: Path | None = None, allow_network: bool = True) -> Path:
    """Require a complete engine directory and fail rather than ship broken OCR."""
    engine_dir = Path(engine_dir)
    if not (engine_dir / 'tenno_engine.exe').is_file():
        raise OcrBundleError('Сначала собери Python engine через PyInstaller')
    dst = engine_dir / 'tools' / 'tesseract'
    if valid_payload(dst):
        return dst
    src = locate_source(source)
    dst.mkdir(parents=True, exist_ok=True)
    # Windows Tesseract has sibling DLLs; preserve them all. Do not ship every
    # installed training language (large) or developer tools.
    for item in src.iterdir():
        if item.is_file() and (item.suffix.lower() in ('.exe','.dll') or
                               item.name.lower().startswith(('license','copying','notice'))):
            # Only the executable actually used by OCR.
            if item.suffix.lower() != '.exe' or item.name.lower() == 'tesseract.exe':
                shutil.copy2(item, dst / item.name)
    trained = dst / 'tessdata'
    trained.mkdir(exist_ok=True)
    for code in ('eng','rus'):
        _model(src, trained / (code + '.traineddata'), code, allow_network=allow_network)
    for extra in ('configs','tessconfigs'):
        if (src/'tessdata'/extra).is_dir():
            shutil.copytree(src/'tessdata'/extra, trained/extra, dirs_exist_ok=True)
    if not valid_payload(dst):
        raise OcrBundleError('Неполная OCR-поставка: не хватает tesseract.exe или русской/английской модели')
    return dst


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('engine_dir',type=Path)
    parser.add_argument('--source',type=Path)
    args=parser.parse_args()
    print('Bundled OCR:',stage(args.engine_dir,source=args.source))

if __name__=='__main__':
    main()
