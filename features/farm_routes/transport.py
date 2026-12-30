"""One private in-memory snapshot at a time; no account or inventory writes."""
import json
import secrets
from collections import deque
from threading import Timer

from . import farm_snapshot

# Worst-case escaped non-BMP text stays below the existing 8M IPC frame cap.
PAGE_CHARS = 140_000
TIMEOUT = 45


def _release(engine, token):
    with engine.lock:
        current = getattr(engine, '_farm_pages', None)
        if current and current[0] == token:
            engine._farm_pages = None
            current[2].cancel()


def read_page(engine, args):
    if not isinstance(args, dict) or set(args) - {'cursor'}:
        raise ValueError('Ожидался запрос локального снимка.')
    if 'cursor' in args:
        token = args['cursor']
        with engine.lock:
            current = getattr(engine, '_farm_pages', None)
            if not isinstance(token, str) or not current or current[0] != token:
                raise ValueError('Снимок маршрутов истёк. Обнови данные.')
            part = current[1].popleft()
            if current[1]:
                return {'text': part, 'cursor': token}
            _release(engine, token)
            return {'text': part, 'cursor': None}

    data = farm_snapshot(engine, world=getattr(engine, '_farm_world', None))
    text = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    first = text[:PAGE_CHARS]
    token = None
    with engine.lock:
        previous = getattr(engine, '_farm_pages', None)
        if previous:
            _release(engine, previous[0])
        if len(text) > PAGE_CHARS:
            token = secrets.token_hex(16)
            pages = deque(text[i:i + PAGE_CHARS] for i in range(PAGE_CHARS, len(text), PAGE_CHARS))
            timer = Timer(TIMEOUT, _release, args=(engine, token))
            timer.daemon = True
            engine._farm_pages = (token, pages, timer)
            timer.start()
    return {'text': first, 'cursor': token}
