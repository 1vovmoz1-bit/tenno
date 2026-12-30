"""Check an existing source checkout without installing dependencies or packaging."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / 'electron_ui'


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
            local = os.environ.get('LOCALAPPDATA')
            if os.name == 'nt' and local:
                ocr = Path(local) / 'Programs/Tesseract-OCR/tesseract.exe'
                if ocr.is_file():
                    env.setdefault('TESSERACT_CMD', str(ocr))

            def run(args, cwd=ROOT):
                subprocess.run(args, cwd=cwd, env=env, check=True)
            print('Checking source; Python packages come from requirements.txt.', flush=True)
            for where in ('.', 'tests'):
                run([sys.executable, '-m', 'unittest', 'discover', '-s', where, '-v'])
            # Explicit paths work on Windows too (cmd.exe does not expand Unix globs).
            test_files = sorted(UI.glob('native/*.test.cjs')) + sorted(UI.glob('src/*.test.mjs'))
            run([node, '--test', *(p.relative_to(UI) for p in test_files)], UI)
            run([node, 'node_modules/vite/bin/vite.js', 'build'], UI)
            for page in ('index.html', 'game-guide.html', 'trade-desk.html'):
                if not (UI / 'dist' / page).is_file():
                    print('Missing renderer entrypoint: ' + page, file=sys.stderr)
                    return 1
            if os.name == 'nt' and os.environ.get('GITHUB_ACTIONS') == 'true':
                run([node, 'node_modules/electron/cli.js', 'scripts/check-repricing.cjs'], UI)
                env['TENNO_CHECK_PYTHON'] = sys.executable
                run([node, 'node_modules/electron/cli.js', 'scripts/check-farm-routes.cjs'], UI)
    except subprocess.CalledProcessError as e:
        return e.returncode
    print('Checks passed. See test output for optional/skipped checks.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
