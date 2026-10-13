"""Optional, explicit Warframe Market login and confirmed WebSocket status control.

Security: Never reads browser/AlecaFrame credentials; never saves passwords or
JWT to disk, never adds secrets to logs. Compatible with documented WFM ws routes.
Browser login is kept separate; client needs an explicitly granted API credential.
"""
from __future__ import annotations
from diagnostics import log_exception

import json
import queue
import threading
import time
import uuid
from typing import Callable

WS_URL = "wss://ws.warframe.market/socket"
STATUS_LABELS = {"ingame": "В игре", "online": "Онлайн", "invisible": "Невидимый"}
USER_AGENT = "TennoTrade/0.3.1 (Windows desktop assistant)"


class WFMStatusError(RuntimeError):
    pass


def normalize_token(raw: str) -> str:
    token = raw.strip()
    for prefix in ("JWT ", "Bearer "):
        if token.lower().startswith(prefix.lower()):
            token = token[len(prefix):].strip()
    if not token or any(ch.isspace() for ch in token) or len(token) > 8192:
        raise WFMStatusError("Некорректный ключ авторизации.")
    return token


class WFMStatusClient:
    """WebSocket runs on one background thread. Event callback MUST be thread-safe.

    events: (name, detail), e.g. ('confirmed','ingame'), ('error', text).
    set_status queues a request; only :ok / authoritative status stream confirms it.
    """
    def __init__(self, emit: Callable[[str, str], None], connector=None):
        self.emit = emit
        self.connector = connector
        self._commands = queue.Queue()
        self._thread: threading.Thread | None = None
        self._running = False
        self._ready = False
        self._authenticated = False
        self._ws = None
        self.server_status = "unknown"
        self._pending = {}

    @property
    def ready(self) -> bool:
        return self._ready and self._running

    def connect(self, token: str) -> None:
        if self._running:
            raise WFMStatusError("Подключение уже выполняется. Сначала отключитесь.")
        token = normalize_token(token)
        self._running = True
        self._ready = False
        self._authenticated = False
        self.server_status = "unknown"
        self._thread = threading.Thread(target=self._run, args=(token,), daemon=True,
                                        name="WFM status connection")
        self._thread.start()

    def set_status(self, status: str) -> bool:
        if status not in STATUS_LABELS:
            raise ValueError("Unsupported market status")
        if not self.ready:
            return False
        self._commands.put(status)
        return True

    def disconnect(self) -> None:
        self._running = False
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:
                pass
        self._ready = False
        self._authenticated = False
        self.server_status = "unknown"
        self._pending.clear()

    def _send(self, route: str, payload=None):
        req_id = uuid.uuid4().hex
        message = {"route": route, "id": req_id}
        if payload is not None:
            message["payload"] = payload
        self._ws.send(json.dumps(message, separators=(",", ":")))
        return req_id

    def _on_message(self, message: dict):
        route = message.get("route", "")
        if route == "@wfm|cmd/auth/signIn:ok":
            self._authenticated = True
            self.emit("signed_in", "Авторизация подтверждена. Ожидаем статус сервера…")
        elif route in ("@wfm|cmd/auth/signIn:error", "@wfm|protect/error"):
            raise WFMStatusError("Ошибка авторизации или доступа к Warframe Market.")
        elif route == "@wfm|event/status/set":
            payload = message.get("payload") or {}
            status = payload.get("status", "unknown")
            if status not in STATUS_LABELS:
                status = "unknown"
            self.server_status = status
            if self._authenticated and not self._ready:
                self._ready = True
                self.emit("ready", status)
            elif self._ready:
                self.emit("confirmed", status)
        elif route == "@wfm|cmd/status/set:ok":
            payload = message.get("payload") or {}
            status = payload.get("status", "unknown")
            self._pending.pop(message.get("id"), None)
            self.server_status = status if status in STATUS_LABELS else "unknown"
            self.emit("confirmed", self.server_status)
        elif route == "@wfm|cmd/status/set:error":
            self._pending.pop(message.get("id"), None)
            self.emit("error", "Изменение статуса отклонено сервером.")

    def _run(self, token: str):
        try:
            if self.connector is None:
                import websocket
                ws = websocket.create_connection(WS_URL, timeout=9, subprotocols=["wfm"],
                                header={"User-Agent": USER_AGENT})
            else:
                ws = self.connector()
            self._ws = ws
            ws.settimeout(0.65)
            self._send("@wfm|cmd/auth/signIn", {"token": token})
            started = time.monotonic()
            while self._running:
                if self._ready:
                    try:
                        status = self._commands.get_nowait()
                    except queue.Empty:
                        pass
                    else:
                        ident = self._send("@wfm|cmd/status/set",
                                           {"status": status, "duration": None, "activity": None})
                        self._pending[ident] = status
                        self.emit("requested", status)
                if not self._ready and time.monotonic() - started > 16:
                    raise WFMStatusError("Сервер не подтвердил авторизацию и текущий статус (тайм-аут).")
                try:
                    message = ws.recv()
                    if not message:
                        raise WFMStatusError("Соединение WebSocket закрылось.")
                    data = json.loads(message)
                    if isinstance(data, dict):
                        self._on_message(data)
                except TimeoutError:
                    pass
                except Exception as ex:
                    # websocket-client's timeout exception is its own class.
                    if ex.__class__.__name__ in ("WebSocketTimeoutException", "TimeoutError"):
                        continue
                    raise
        except WFMStatusError as ex:
            if self._running:
                log_exception('app', 'wfm-status', ex)
            if self._running:
                self.emit("error", str(ex))
        except Exception as ex:
            if self._running:
                log_exception('app', 'wfm-websocket', ex)
                self.emit("error", f"Ошибка WebSocket: {type(ex).__name__}. Проверь подключение и авторизацию.")
        finally:
            self._running = False
            self._ready = False
            self._authenticated = False
            if self._ws is not None:
                try:self._ws.close()
                except Exception:pass
            self._ws = None
            self._pending.clear()
            self.emit("disconnected", "Отключено")
