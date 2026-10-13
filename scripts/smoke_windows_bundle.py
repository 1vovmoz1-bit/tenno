"""Runtime smoke test for built Windows Electron + frozen Python + OCR payload.

Run on Windows: python scripts/smoke_windows_bundle.py electron_ui/release_stage/win-unpacked
Does not require Warframe, credentials, or an active WFM account.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
from queue import Queue, Empty
import subprocess
import sys
import threading
import tempfile


def verify_unpacked(folder: Path):
    from tesseract_bundle import valid_payload
    folder = Path(folder)
    app = folder / 'TENNO TRADE Desktop.exe'
    asar = folder / 'resources' / 'app.asar'
    engine = folder / 'resources' / 'tenno_engine' / 'tenno_engine.exe'
    ocr = engine.parent / 'tools' / 'tesseract'
    for f in (app, asar, engine):
        if not f.is_file() or f.stat().st_size < 100:
            raise RuntimeError('Installer is missing essential file: ' + str(f))
    if not valid_payload(ocr):
        raise RuntimeError('Bundled OCR models or executable missing: '+str(ocr))
    env = os.environ.copy()
    env['TESSDATA_PREFIX'] = str(ocr/'tessdata')
    result = subprocess.run([str(ocr/'tesseract.exe'), '--list-langs'],
                            capture_output=True, text=True, errors='replace', timeout=20, env=env)
    languages = set((result.stdout + '\n' + result.stderr).split())
    if result.returncode or not {'eng', 'rus'} <= languages:
        raise RuntimeError('Bundled OCR failed to run with eng+rus: '+result.stdout+' '+result.stderr)
    print('PASS: Tesseract executable / eng+rus models')
    diagnostic_root=tempfile.TemporaryDirectory(prefix='tenno_smoke_diag_')
    # The frozen engine must write its new diagnostics into the expected
    # LOCALAPPDATA location without touching the user's real installation.
    env['LOCALAPPDATA']=diagnostic_root.name
    pipe = subprocess.Popen([str(engine)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, cwd=str(engine.parent), env=env,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    events = Queue()
    def reader():
        try:
            for raw in pipe.stdout:
                events.put(raw)
        finally:
            events.put(None)
    threading.Thread(target=reader, daemon=True).start()
    try:
        def get_line(wait=45):
            try: raw = events.get(timeout=wait)
            except Empty: raise RuntimeError('Frozen Python engine timed out') from None
            if raw is None:
                err=pipe.stderr.read(3000).decode('utf-8','replace')
                raise RuntimeError('Frozen Python engine stopped unexpectedly: '+err)
            return json.loads(raw)
        ready=False
        for _ in range(10):
            value=get_line()
            if value.get('event') == 'ready':
                ready=True; break
        if not ready: raise RuntimeError('Frozen backend never announced ready')
        pipe.stdin.write(b'{"id":1,"command":"status","args":{}}\n')
        pipe.stdin.flush()
        reply = None
        for _ in range(30):
            value=get_line(25)
            if value.get('id') == 1:
                reply=value; break
        if not reply or not reply.get('ok'):
            raise RuntimeError('Frozen backend failed status request: '+repr(reply))
        print('PASS: packaged Python engine IPC round-trip')
        # Exercise Cyrillic directly in the actual frozen engine. A Windows
        # cp1251/UTF-8 mismatch used to turn every planet name into U+FFFD.
        pipe.stdin.write(b'{"id":2,"command":"unknown","args":{}}\n')
        pipe.stdin.flush()
        unicode_reply = None
        for _ in range(30):
            value = get_line(25)
            if value.get('id') == 2:
                unicode_reply = value
                break
        if not unicode_reply or unicode_reply.get('ok') is not False or unicode_reply.get('error') != 'Неизвестная команда':
            raise RuntimeError('Frozen backend Unicode IPC mismatch: ' + repr(unicode_reply))
        print('PASS: packaged Python engine Cyrillic IPC round-trip')
        diagnostic=Path(diagnostic_root.name)/'TennoTrade'/'logs'/'worldstate.txt'
        if not diagnostic.is_file() or 'engine_start' not in diagnostic.read_text(encoding='utf-8'):
            raise RuntimeError('Frozen engine does not write UTF-8 worldstate diagnostics')
        print('PASS: frozen Python diagnostics created in LOCALAPPDATA')
    finally:
        if pipe.stdin and not pipe.stdin.closed: pipe.stdin.close()
        try: pipe.wait(timeout=8)
        except subprocess.TimeoutExpired: pipe.kill(); pipe.wait(timeout=4)
        diagnostic_root.cleanup()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('unpacked_dir',type=Path)
    args=parser.parse_args()
    # This imported module lives in source root, one level above scripts/.
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    verify_unpacked(args.unpacked_dir)

if __name__ == '__main__':
    main()
