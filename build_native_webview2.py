"""Build a tiny WinForms WebView2 host on Windows using .NET Framework CSC.

Fetches the official Microsoft WebView2 SDK (NOT Chromium) once from NuGet.
Uses built-in Windows .NET Framework C# compiler; does not require Visual Studio,
.NET SDK, Python on the target PC, pywebview, Qt or pythonnet.
"""
from __future__ import annotations

import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
VERSION = '1.0.4258.31'
PACKAGE_URL = (f'https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{VERSION}/'
               f'microsoft.web.webview2.{VERSION}.nupkg')
NATIVE = ROOT / 'native_webview2'
EXPECTED = ('WFMLogin.exe', 'Microsoft.Web.WebView2.Core.dll',
            'Microsoft.Web.WebView2.WinForms.dll', 'WebView2Loader.dll')


def source_files() -> list[Path]:
    return [NATIVE / 'WFMLogin.cs']


def runtime_artifacts(directory: Path) -> list[Path]:
    return [directory / file for file in EXPECTED]


def sdk_archive(cache: Path) -> Path:
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / ('microsoft.web.webview2.' + VERSION + '.nupkg')
    if not target.is_file():
        temporary = target.with_suffix('.download')
        try:
            with urllib.request.urlopen(PACKAGE_URL, timeout=45) as response, temporary.open('wb') as output:
                shutil.copyfileobj(response, output)
            with zipfile.ZipFile(temporary) as package:
                if package.testzip():
                    raise RuntimeError('SDK archive is corrupt')
            temporary.replace(target)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise RuntimeError('Не удалось скачать официальный Microsoft.Web.WebView2 SDK с NuGet. '
                               'Проверь доступ к api.nuget.org на компьютере сборки.') from None
    return target


def sdk_members(archive: Path) -> dict[str, str]:
    with zipfile.ZipFile(archive) as z:
        entries = z.namelist()
    def choose(end: str):
        selected = [name for name in entries if name.casefold().endswith(end.casefold())]
        if len(selected) != 1:
            raise RuntimeError(f'В пакете Microsoft WebView2 SDK не найден {end}')
        return selected[0]
    return {
        'Microsoft.Web.WebView2.Core.dll': choose('lib/net462/Microsoft.Web.WebView2.Core.dll'),
        'Microsoft.Web.WebView2.WinForms.dll': choose('lib/net462/Microsoft.Web.WebView2.WinForms.dll'),
        'WebView2Loader.dll': choose('runtimes/win-x64/native/WebView2Loader.dll'),
    }


def csc_executable(*, windir: Path | None = None) -> Path:
    base = windir or Path(os.environ.get('WINDIR', r'C:\Windows'))
    for directory in ('Framework64', 'Framework'):
        executable = base / 'Microsoft.NET' / directory / 'v4.0.30319' / 'csc.exe'
        if executable.is_file():
            return executable
    raise RuntimeError('Не найден компилятор .NET Framework (csc.exe). '
                       'На Windows 11 требуется компонент .NET Framework 4.8.')


def build(*, destination: Path | None = None, cache: Path | None = None,
          csc: Path | None = None) -> Path:
    if sys.platform != 'win32':
        raise RuntimeError('Нативный WebView2-хост собирается только на Windows.')
    if platform.machine().lower() not in ('amd64', 'x86_64'):
        raise RuntimeError('Нативный WebView2-хост пока поддерживает Windows x64.')
    destination = destination or NATIVE / 'build'
    cache = cache or Path(os.environ.get('LOCALAPPDATA', str(ROOT))) / 'TennoTrade' / 'build_cache'
    if all(p.is_file() for p in runtime_artifacts(destination)) and \
            (destination / 'WFMLogin.exe').stat().st_mtime >= source_files()[0].stat().st_mtime:
        return destination
    archive = sdk_archive(cache)
    members = sdk_members(archive)
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as package:
        for dest, member in members.items():
            (destination / dest).write_bytes(package.read(member))
    compiler = csc or csc_executable()
    output = destination / 'WFMLogin.exe'
    command = [str(compiler), '/nologo', '/target:winexe', '/platform:x64',
               '/codepage:65001',
               '/out:' + str(output), '/reference:System.dll',
               '/reference:System.Core.dll', '/reference:System.Drawing.dll',
               '/reference:System.Windows.Forms.dll',
               '/reference:' + str(destination / 'Microsoft.Web.WebView2.Core.dll'),
               '/reference:' + str(destination / 'Microsoft.Web.WebView2.WinForms.dll'),
               str(source_files()[0])]
    result = subprocess.run(command, capture_output=True, text=True, errors='replace')
    if result.returncode:
        output.unlink(missing_ok=True)
        raise RuntimeError('Ошибка компиляции нативного WFM WebView2:\n' +
                           (result.stdout + '\n' + result.stderr)[-5000:])
    if not all(p.is_file() and p.stat().st_size > 1024 for p in runtime_artifacts(destination)):
        raise RuntimeError('Нативный WebView2-хост скомпилирован не полностью.')
    return destination


if __name__ == '__main__':
    try:
        print('Native WFM WebView2:', build(), flush=True)
    except Exception as exc:
        print('NATIVE WFM BUILD FAILED: ' + str(exc), file=sys.stderr)
        sys.exit(1)
