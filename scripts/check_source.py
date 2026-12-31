"""Check an existing source checkout without installing dependencies or packaging."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / 'electron_ui'
PY_SYNTAX = 'core.py planner.py wfm_trade.py electron_bridge.py relic_auto.py relic_scanner.py world_events.py'.split()
JS_SYNTAX = 'main.cjs world-overlay-utils.cjs log-watcher.cjs game-info-payload.cjs trade-notification.cjs'.split()
# Source resources checked by the old Windows patch ZIP jobs, plus built/overlay resources.
UI_FILES = (
    'dist/index.html', 'dist/game-guide.html', 'dist/trade-desk.html', 'dist/audio/trade_notification.wav',
    'native/world-overlay.html', 'native/relic-overlay.html', 'native/game-info-overlay.html',
    'native/overlay.html', 'native/overlay-preload.cjs', 'native/preload.cjs', 'src/App.svelte',
    'src/ItemDatabase.svelte', 'src/theme.css', 'src/inventory-analytics.mjs', 'src/worldstate-view.mjs',
)
ELECTRON_SMOKES = ('scripts/check-repricing.cjs', 'scripts/check-farm-routes.cjs')


def test_manifest(root):
    """Single exact file list per runner; namespace subdirectories don't need __init__.py."""
    if any(root.glob('test_*.py')):
        raise ValueError('Python tests belong under tests/, not the repository root.')
    py = sorted(p.relative_to(root) for p in (root / 'tests').rglob('test_*.py'))
    js = sorted(p.relative_to(root) for folder in ('electron_ui/native', 'electron_ui/src', 'tests')
                for p in (root / folder).rglob('*.test.*') if p.suffix in {'.cjs', '.mjs', '.js'})
    if not py or not js:
        raise ValueError('Empty Python or Node test manifest; check the source checkout.')
    return py, js


def check_assets(ui):
    for name in UI_FILES:
        if not (ui / name).is_file():
            raise ValueError('Missing source or production resource: ' + name)
    for name in ('platinum.png', 'ducats.png'):
        icon = ui / 'dist/wukong/ui' / name
        if not icon.is_file() or icon.stat().st_size < 100:
            raise ValueError('Missing or truncated currency icon: ' + name)
    main = (ui / 'native/main.cjs').read_text(encoding='utf-8')
    for handler in ('relic_closed', 'hideRelicOverlay'):
        if handler not in main:
            raise ValueError('Missing relic overlay lifecycle handler: ' + handler)


def main():
    node = shutil.which('node')
    version = subprocess.run([node, '-p', 'process.versions.node'], capture_output=True, text=True) if node else None
    if (not version or version.returncode or tuple(map(int, version.stdout.strip().split('.')[:2])) < (22, 12)
            or not (UI / 'node_modules/vite/bin/vite.js').is_file()):
        print('Install Node.js 22.12+ and run npm ci --prefix electron_ui first.', file=sys.stderr)
        return 2
    try:
        # Keep test caches, diagnostics and the fake price record out of the user's profile.
        with tempfile.TemporaryDirectory(prefix='tenno-check-') as folder:
            env = dict(os.environ, LOCALAPPDATA=folder, PYTHONUTF8='1')
            env['PYTHONPATH'] = os.pathsep.join(filter(None, (str(ROOT), env.get('PYTHONPATH'))))
            local = os.environ.get('LOCALAPPDATA')
            if os.name == 'nt' and local:
                ocr = Path(local) / 'Programs/Tesseract-OCR/tesseract.exe'
                if ocr.is_file():
                    env.setdefault('TESSERACT_CMD', str(ocr))

            def run(args, cwd=ROOT):
                subprocess.run(args, cwd=cwd, env=env, check=True)

            py_tests, js_tests = test_manifest(ROOT)
            print(f'Checking {len(py_tests)} Python and {len(js_tests)} Node test files.', flush=True)
            run([sys.executable, '-m', 'py_compile', *PY_SYNTAX])
            for name in JS_SYNTAX:
                run([node, '--check', 'native/' + name], UI)
            # Passing module names avoids package-only discovery and cmd.exe glob expansion.
            modules = ['.'.join(path.with_suffix('').parts) for path in py_tests]
            run([sys.executable, '-m', 'unittest', '-v', *modules])
            run([node, 'node_modules/vite/bin/vite.js', 'build'], UI)
            check_assets(UI)
            env['TENNO_TEST_DIST'] = str(UI / 'dist')  # Optional browser test reuses this exact build.
            run([node, '--test', *(ROOT / path for path in js_tests)], UI)
            if os.name == 'nt':
                env['TENNO_AUDIO_PATH'] = str((UI / 'public/audio/trade_notification.wav').resolve(strict=True))
                run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                     '$ErrorActionPreference="Stop"; $sound=New-Object System.Media.SoundPlayer($env:TENNO_AUDIO_PATH); '
                     '$sound.Load(); if (-not $sound.IsLoadCompleted) {throw "WAV could not be loaded"}'])
                if os.environ.get('GITHUB_ACTIONS') == 'true':
                    env['TENNO_CHECK_PYTHON'] = sys.executable
                    for smoke in ELECTRON_SMOKES:
                        run([node, 'node_modules/electron/cli.js', smoke], UI)
                    run([node, str(ROOT / 'tests/overlay/guide-keyboard.cjs')], UI)
    except subprocess.CalledProcessError as e:
        return e.returncode
    except (OSError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    print('Checks passed. See test output for optional/skipped checks.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
