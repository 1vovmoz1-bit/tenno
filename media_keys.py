"""Pure, dependency-free validation of safe CDN artwork keys.

The Electron Python engine uses this module without loading Tkinter or Pillow.
"""
from __future__ import annotations


def validated_name(name: str | None) -> str | None:
    if not isinstance(name, str) or not name or len(name) > 220:
        return None
    if name.startswith(('/', '\\')) or '\\' in name or '?' in name or '#' in name or ':' in name:
        return None
    if any(piece in ('.', '..', '') for piece in name.split('/')):
        return None
    if not all(ch.isascii() and (ch.isalnum() or ch in '/._-') for ch in name):
        return None
    return name
