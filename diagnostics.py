"""Privacy-conscious, rotating diagnostics shared by the GUI and WFM browser helper.

Only errors, program stages and selected non-secret environment data are logged.
Do not pass credentials, HTTP bodies, cookies, account details or raw IPC arguments.
"""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import platform
import re
import sys
import threading
import traceback
import uuid

LOG_LIMIT = 2 * 1024 * 1024
BACKUPS = 2
_WRITE_LOCK = threading.RLock()

# Defense in depth: exceptions from external dependencies may contain credentials.
_SECRET_RULES = (
    # authorization headers, cookies and usual key=value syntax
    (re.compile(r"(?i)\b(authorization|proxy-authorization|cookie|set-cookie)\b\s*[:=]\s*[^\r\n]+"), r"\1=[REDACTED]"),
    (re.compile(r"(?i)\b(jwt|access_token|refresh_token|id_token|token|authkey|password|passwd|secret|api[_-]?key)\b\s*[:=]\s*[^\s,;]+"), r"\1=[REDACTED]"),
    (re.compile(r"(?i)([?&](?:jwt|access_token|refresh_token|token|authkey|password|secret|key)=)[^&#\s]+"), r"\1[REDACTED]"),
    # JSON strings printed as errors; preserve key name, not value.
    (re.compile(r'''(?i)(["'](?:jwt|access_token|refresh_token|id_token|token|authkey|password|secret|cookie)["']\s*:\s*["'])[^"']+'''), r"\1[REDACTED]"),
    # raw JWTs and the one-use 64-digit IPC authentication key
    (re.compile(r"\beyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b"), "[REDACTED_JWT]"),
    (re.compile(r"(?i)(?<![a-f0-9])[a-f0-9]{64}(?![a-f0-9])"), "[REDACTED_KEY]"),
)


def sanitize(value: object) -> str:
    """Strip secrets from untrusted error text; no exception locals or HTTP bodies."""
    text = str(value).replace('\x00', '')
    for pattern, replacement in _SECRET_RULES:
        text = pattern.sub(replacement, text)
    return text[:24000] + ('\n[TRUNCATED]' if len(text) > 24000 else '')


def log_folder() -> Path:
    base = os.environ.get('LOCALAPPDATA')
    if base:
        return Path(base) / 'TennoTrade' / 'logs'
    if os.name == 'nt':
        return Path.home() / 'AppData' / 'Local' / 'TennoTrade' / 'logs'
    return Path.home() / '.local' / 'share' / 'TennoTrade' / 'logs'


def log_path(component: str = 'app') -> Path:
    safe = re.sub('[^a-z0-9_-]', '_', component.lower())[:45] or 'app'
    return log_folder() / (safe + '.log')


def _append(path: Path, data: str) -> None:
    try:
        with _WRITE_LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size + len(data.encode('utf-8')) > LOG_LIMIT:
                oldest = path.with_name(path.name + f'.{BACKUPS}')
                if oldest.exists():
                    oldest.unlink()
                for index in range(BACKUPS, 1, -1):
                    previous = path.with_name(path.name + f'.{index - 1}')
                    if previous.exists():
                        previous.replace(path.with_name(path.name + f'.{index}'))
                path.replace(path.with_name(path.name + '.1'))
            with path.open('a', encoding='utf-8') as stream:
                stream.write(data)
    except OSError:
        # Logging must never cause another crash, including read-only directories.
        pass


def log_event(component: str, stage: str, *, level: str = 'INFO', details=None) -> str:
    incident = uuid.uuid4().hex[:10]
    stamp = datetime.now().astimezone().isoformat(timespec='seconds')
    lines = [f'{stamp} | {level} | {incident} | {sanitize(stage)} | thread={threading.current_thread().name}']
    if details:
        for key, value in details.items():
            # Whitelist of diagnostic data keys; do not accidentally dump secrets.
            if key in ('os', 'platform', 'python', 'frozen', 'version', 'arch', 'entrypoint',
                       'runtime', 'code', 'result', 'component', 'target', 'attempt',
                       'dpi_status', 'dpi_system', 'tk_scaling', 'tk_patchlevel',
                       'screen_px', 'logical_dpi', 'engine'):
                lines.append(f'  {key}: {sanitize(value)}')
    _append(log_path(component), '\n'.join(lines) + '\n')
    return incident


def log_exception(component: str, stage: str, exc: BaseException, *, details=None) -> str:
    incident = uuid.uuid4().hex[:10]
    stamp = datetime.now().astimezone().isoformat(timespec='seconds')
    header = f'{stamp} | ERROR | {incident} | {sanitize(stage)} | thread={threading.current_thread().name}\n'
    if details:
        header += ''.join(f'  {k}: {sanitize(v)}\n' for k, v in details.items()
                          if k in ('os', 'platform', 'python', 'frozen', 'version', 'arch',
                                   'entrypoint', 'runtime', 'code', 'result', 'component', 'target', 'attempt'))
    try:
        tb = ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    except Exception:
        tb = type(exc).__name__ + ': [failed to render traceback]'
    _append(log_path(component), header + sanitize(tb) + '\n---\n')
    return incident


def log_startup(component: str, version: str) -> None:
    """Log useful and deliberately narrow OS/runtime context, not environment dump."""
    log_event(component, 'application-start', details={
        'version': version,
        'os': platform.platform(),
        'arch': platform.machine(),
        'python': platform.python_version(),
        'frozen': bool(getattr(sys, 'frozen', False)),
        'entrypoint': Path(sys.executable).name,
    })


def install_exception_hooks(component: str, root=None) -> None:
    """Catch crashes in uncaught code, worker threads and Tk callback dispatch."""
    def on_unhandled(typ, exc, tb):
        if issubclass(typ, (KeyboardInterrupt, SystemExit)):
            return
        if exc.__traceback__ is None and tb is not None:
            exc = exc.with_traceback(tb)
        log_exception(component, 'uncaught-main-thread', exc)
    sys.excepthook = on_unhandled

    if hasattr(threading, 'excepthook'):
        def on_thread(args):
            if issubclass(args.exc_type, SystemExit):
                return
            exception = args.exc_value
            if exception.__traceback__ is None and args.exc_traceback is not None:
                exception = exception.with_traceback(args.exc_traceback)
            log_exception(component, 'uncaught-worker-thread', exception)
        threading.excepthook = on_thread

    if root is not None:
        def on_callback(typ, exc, tb):
            if exc.__traceback__ is None and tb is not None:
                exc = exc.with_traceback(tb)
            incident = log_exception(component, 'tkinter-callback', exc)
            # The callback exception has already been saved with a traceback.
            # Never create a modal popup for errors; the app owns the footer.
            try:
                notify = getattr(root, '_notice', None)
                if callable(notify):
                    notify('Ошибка интерфейса',
                           f'Сбой интерфейса. Код диагностики: {incident}. Подробности — logs/app.log',
                           level='error')
            except Exception:
                pass
        root.report_callback_exception = on_callback
