"""Bounded, privacy-safe diagnostics of the public WFCD worldstate.

One append-only UTF-8 text file. Never write response bodies, arbitrary URLs,
request headers, user/account identifiers, tokens or exception messages.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
import re
import sys

from diagnostics import _append, log_folder, sanitize

WORLDSTATE_LOG = log_folder() / 'worldstate.txt'
_ALLOWED_FIELDS = frozenset({
    'attempt', 'endpoint', 'stage', 'result', 'source', 'http_status', 'error_type',
    'reason', 'elapsed_ms', 'body_bytes', 'field', 'state', 'expiry_remaining_s',
    'cycle_count', 'fissure_count', 'count', 'missing', 'pid', 'frozen', 'version',
})
_SAFE_VALUE = re.compile(r'[^\w\d .,:;=|+\-/()а-яА-ЯёЁ]', re.UNICODE)


def log_world(event: str, **details: object) -> None:
    """Record only predetermined metadata. Invalid keys are ignored."""
    values=[]
    for key, value in details.items():
        if key not in _ALLOWED_FIELDS or value is None:
            continue
        if isinstance(value, bool):
            cleaned='true' if value else 'false'
        elif isinstance(value, (int, float)):
            cleaned=str(round(value, 2))
        else:
            cleaned=_SAFE_VALUE.sub('_', sanitize(value).replace('\r', ' ').replace('\n', ' '))[:130]
        values.append(f'{key}={cleaned}')
    stage=re.sub(r'[^a-z_]', '_', str(event).lower())[:60]
    timestamp=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    _append(WORLDSTATE_LOG, f'{timestamp} | {stage}'+(' | '+' | '.join(values) if values else '')+'\n')


def log_world_start(version: str) -> None:
    log_world('engine_start', version=version, frozen=bool(getattr(sys, 'frozen', False)), pid=os.getpid())
