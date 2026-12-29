"""Reliable, logged TENNO TRADE Windows installer / portable builder.

Run via BUILD_ELECTRON_WINDOWS.cmd (Windows only). This file is also
importable for non-Windows structural tests; no network calls at import time.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parent
UI = ROOT / 'electron_ui'
RELEASE = UI / 'release'
STAGING = UI / 'release_stage'
LOGDIR = ROOT / 'build_logs'

class BuildError(Exception):
    pass

class Build:
    def __init__(self, mode='portable'):
        self.mode = mode
        self.log = None
        self.current_step = 'Initialization'
        self.warnings = []

    def say(self, msg):
        print(msg, flush=True)
        if self.log:
            self.log.write(msg + '\n')
            self.log.flush()

    def run(self, command, *, cwd=ROOT, required=True, env=None):
        # Explicit argument vector; no shell expansion of project folder names.
        command = [str(x) for x in command]
        self.say('  $ ' + ' '.join(command))
        try:
            proc = subprocess.Popen(command, cwd=str(cwd), env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                                    errors='replace', bufsize=1)
            for line in proc.stdout:
                self.say(line.rstrip('\r\n'))
            code = proc.wait()
        except OSError as exc:
            code = 127
            self.say(f'  Process could not start: {exc}')
        if code and required:
            raise BuildError(f'{self.current_step} failed (exit code {code}). See the log.')
        return code == 0

    def check(self, ok, message):
        if not ok:
            raise BuildError(message)

    def step(self, number, message):
        self.current_step = message
        self.say(f'\n[{number}/7] {message}')

    def start(self):
        if os.name != 'nt':
            print('ERROR: Portable build requires Windows 10/11 x64.', file=sys.stderr)
            return 2
        if sys.version_info < (3, 11):
            print('ERROR: Python 3.11+ x64 is required.', file=sys.stderr)
            return 2
        if sys.maxsize <= 2**32:
            print('ERROR: 64-bit Python is required for a Windows x64 EXE.', file=sys.stderr)
            return 2
        if self.mode not in ('installer','portable','dir'):
            print('ERROR: Unknown build mode.', file=sys.stderr)
            return 2
        LOGDIR.mkdir(exist_ok=True)
        name='build_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S') + '.log'
        with (LOGDIR / name).open('w', encoding='utf-8') as log:
            self.log=log
            self.say('TENNO TRADE 0.6.5 | Visual Master 0.5.1 | mode=' + self.mode)
            self.say('Log: ' + str(LOGDIR / name))
            try:
                self.build()
                self.say('\nSUCCESS. Build output is ready.')
                for warning in self.warnings:
                    self.say('WARNING: ' + warning)
                return 0
            except (BuildError, OSError, subprocess.SubprocessError) as exc:
                self.say('\nBUILD FAILED at: ' + self.current_step)
                self.say(str(exc))
                self.say('Previously successful installers and portable EXEs were not overwritten.')
                return 1
            finally:
                self.log=None

    def _prune_pyinstaller_work(self):
        work = UI / '_pybuild'
        if not work.is_dir():
            return
        for entry in work.iterdir():
            if entry.name == '.tenno_engine_sha256':
                continue  # Preserves backend_build_cache.is_current().
            try:
                if entry.is_dir():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
            except OSError as exc:
                self.warnings.append('Cannot clear PyInstaller temporary file: ' + str(exc))

    def _prune_packaging_stage(self):
        # Only after a validated release artifact has been published. Failure
        # never touches the previous working installer or its logs.
        if self.mode not in ('installer', 'portable'):
            return
        if STAGING.exists():
            try:
                shutil.rmtree(STAGING)
                self.say('Removed redundant release_stage; installer/portable EXE preserved.')
            except OSError as exc:
                self.warnings.append('Temporary release_stage could not be removed: ' + str(exc))

    def build(self):
        self.step(1, 'Check Python / Node and dependencies')
        self.check(shutil.which('node') is not None, 'Node.js 22+ is missing from PATH.')
        self.check(shutil.which('npm.cmd') or shutil.which('npm'), 'npm was not found. Reinstall Node.js 22+.')
        # node -e exits nonzero if major version is too old.
        self.run(['node', '-e', 'process.exit(+process.versions.node.split(".")[0] >= 22 ? 0 : 1)'])
        python_imports = ['PyInstaller', 'cryptography', 'psutil', 'websocket', 'PIL', 'pytesseract', 'winotify']
        code='import ' + ', '.join(python_imports)
        self.check((ROOT/'requirements.txt').is_file(), 'Missing requirements.txt in source ZIP.')
        if not self.run([sys.executable, '-c', code], required=False):
            self.say('Installing Python dependencies...')
            self.run([sys.executable, '-m', 'pip', 'install', '-r', str(ROOT/'requirements.txt'), 'pyinstaller'])
            self.run([sys.executable, '-c', code])

        self.step(2, 'Restore or compile Python engine')
        if not self.run([sys.executable, 'backend_build_cache.py', 'check'], required=False):
            self.run([sys.executable, '-m', 'PyInstaller', '--onedir', '--noconfirm',
                      '--name', 'tenno_engine', '--distpath', str(UI/'backend_dist'),
                      '--workpath', str(UI/'_pybuild'), '--specpath', str(UI/'_pybuild'),
                      '--hidden-import', 'websocket', '--hidden-import', 'winotify',
                      '--hidden-import', 'pytesseract', '--collect-submodules', 'PIL',
                      '--exclude-module', 'tkinter', '--exclude-module', 'PIL.ImageTk',
                      'electron_bridge.py'])
            self.check((UI/'backend_dist'/'tenno_engine'/'tenno_engine.exe').is_file(),
                       'PyInstaller did not produce tenno_engine.exe')
            self.run([sys.executable, 'backend_build_cache.py', 'record'])
            # PyInstaller intermediate files can be hundreds of MB. Keep the
            # tiny fingerprint stamp for the incremental cache, not the build tree.
            self._prune_pyinstaller_work()
        self.check((UI/'backend_dist'/'tenno_engine'/'tenno_engine.exe').is_file(),
                   'Bundled Python engine is missing.')

        self.step(3, 'Bundle OCR runtime for offline installer')
        if self.mode == 'installer':
            from tesseract_bundle import stage, valid_payload
            try:
                ocr_dir = stage(UI/'backend_dist'/'tenno_engine')
            except Exception as exc:
                raise BuildError('OCR is required in installer: '+str(exc)) from exc
            self.check(valid_payload(ocr_dir), 'OCR not packaged correctly.')
            self.say('OCR bundled: '+str(ocr_dir))
            self.run([str(ocr_dir/'tesseract.exe'),'--list-langs'],
                     env={**os.environ, 'TESSDATA_PREFIX':str(ocr_dir/'tessdata')})
        else:
            self.say('Portable/dir mode: OCR may be absent; installer mode bundles it.')

        self.step(4, 'Optional native WebView2 host')
        if not self.run([sys.executable, 'build_native_webview2.py'], required=False):
            self.warnings.append('Legacy WebView2 helper could not be built. Electron WFM login remains available. See log.')
            self.say('Continuing with the built-in Electron WFM sign-in fallback.')
        # The electron-builder config selectively includes the native host only
        # when all of its binaries are present; no fake placeholder DLL/EXE.

        self.step(5, 'Check/install Electron UI dependencies')
        npm=shutil.which('npm.cmd') or shutil.which('npm') or 'npm'
        required_files = [UI/'node_modules'/'electron'/'dist'/'electron.exe',
                          UI/'node_modules'/'.bin'/'vite.cmd',
                          UI/'node_modules'/'.bin'/'electron-builder.cmd',
                          UI/'node_modules'/'svelte']
        if not (all(p.exists() for p in required_files)
                and self.run([npm, 'ls', '--depth=0', '--offline'], cwd=UI, required=False)):
            self.say('Installing npm dependencies. First run requires access to registry.npmjs.org and Electron downloads.')
            self.run([npm, 'install', '--no-audit', '--no-fund', '--prefer-offline'], cwd=UI)
        self.check(all(p.exists() for p in required_files), 'npm did not install all required build tools.')

        self.step(6, 'Compile Svelte/Vite renderer')
        if not self.run([sys.executable, 'frontend_build_cache.py', 'check'], required=False):
            self.run([npm, 'run', 'build'], cwd=UI)
            self.check((UI/'dist'/'index.html').is_file(), 'Vite dist/index.html not created.')
            self.run([sys.executable, 'frontend_build_cache.py', 'record'])
        self.check((UI/'dist'/'index.html').is_file(), 'Renderer dist/index.html is missing.')

        self.step(7, 'Package and publish ' + self.mode)
        if STAGING.exists():
            shutil.rmtree(STAGING)
        env=os.environ.copy()
        env['TENNO_BUILD_OUTPUT']=str(STAGING)
        env.setdefault('ELECTRON_CACHE', str(Path(os.environ.get('LOCALAPPDATA',str(ROOT))) / 'TennoTrade' / 'build_cache' / 'electron'))
        env.setdefault('ELECTRON_BUILDER_CACHE', str(Path(os.environ.get('LOCALAPPDATA',str(ROOT))) / 'TennoTrade' / 'build_cache' / 'electron-builder'))
        env.setdefault('npm_config_cache', str(Path(os.environ.get('LOCALAPPDATA',str(ROOT))) / 'TennoTrade' / 'build_cache' / 'npm'))
        pack_script={'installer':'pack:installer','portable':'pack:portable','dir':'pack:dir'}[self.mode]
        args=['run',pack_script]
        # Output remains in staging until a complete successful package exists.
        if self.mode == 'portable' and os.environ.get('TENNO_BUILD_FAST') == '0':
            args.extend(['--', '--config.compression=normal'])
        self.run([npm] + args, cwd=UI, env=env)
        if self.mode == 'installer':
            pkg = json.loads((UI/'package.json').read_text(encoding='utf-8'))
            candidate = STAGING / ('TENNO_TRADE_Setup_' + pkg['version'] + '.exe')
            self.check(candidate.is_file() and candidate.stat().st_size > 1_000_000,
                       'electron-builder did not create the Windows NSIS installer.')
            # Packaging cannot be called successful if engine or OCR were omitted.
            runtime = STAGING/'win-unpacked'/'resources'/'tenno_engine'
            from tesseract_bundle import valid_payload
            self.check((runtime/'tenno_engine.exe').is_file(), 'Installer payload lacks Python engine.')
            self.check(valid_payload(runtime/'tools'/'tesseract'), 'Installer payload lacks working OCR files.')
            self.run([sys.executable, str(ROOT/'scripts'/'smoke_windows_bundle.py'),
                      str(STAGING/'win-unpacked'), '--expected-version', pkg['version']])
            RELEASE.mkdir(parents=True, exist_ok=True)
            final=RELEASE/candidate.name
            try:
                os.replace(candidate,final)
            except PermissionError as exc:
                raise BuildError('Close TENNO TRADE installer and retry.') from exc
            self.say('INSTALLER READY: '+str(final))
            self._prune_packaging_stage()
            self._prune_pyinstaller_work()
        elif self.mode == 'portable':
            candidate=STAGING/'TENNO_TRADE_PORTABLE.exe'
            self.check(candidate.is_file() and candidate.stat().st_size > 1_000_000,
                       'electron-builder did not create a valid portable EXE.')
            RELEASE.mkdir(parents=True, exist_ok=True)
            final=RELEASE/candidate.name
            try:
                os.replace(candidate,final)
            except PermissionError as exc:
                raise BuildError('Cannot replace old portable EXE. Close TENNO TRADE and retry.') from exc
            self.say('READY: ' + str(final))
            self._prune_packaging_stage()
            self._prune_pyinstaller_work()
        else:
            unpacked=STAGING/'win-unpacked'
            self.check(unpacked.is_dir() and (unpacked/'TENNO TRADE Desktop.exe').is_file(),
                       'electron-builder did not create the unpacked Windows application.')
            target=RELEASE/'win-unpacked'
            if target.exists():
                shutil.rmtree(target)
            RELEASE.mkdir(parents=True, exist_ok=True)
            shutil.move(str(unpacked),str(target))
            self.say('READY: ' + str(target/'TENNO TRADE Desktop.exe'))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode', nargs='?', default='installer', choices=('installer','portable','dir'))
    args=parser.parse_args()
    return Build(args.mode).start()

if __name__=='__main__':
    sys.exit(main())
