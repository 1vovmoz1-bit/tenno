"""Russian UI sort keys without changing the engine's process-wide locale.

Electron uses ICU for Intl.Collator('ru'). The target Windows versions ship
ICU as a system component; use it when available, without a Python dependency.
Non-ICU environments still get deterministic Russian / English ordering.
"""
import atexit
from functools import lru_cache
import sys
import unicodedata


def _fallback(text):
    lower = text.lower().replace('й', '\uf000')
    normalized = unicodedata.normalize('NFD', lower)
    primary = ''.join(c for c in normalized if not unicodedata.combining(c)).replace('\uf000', 'й')
    return primary.translate(_RU_FIRST), lower, text.swapcase()


_RU_FIRST = {ord(c): 0x100+i for i,c in enumerate('абвгдежзийклмнопрстуфхцчшщъыьэюя')}
_RU_FIRST.update({x:0x200+x for x in range(ord('a'), ord('z')+1)})
# Punctuation order for the inventory's Russian / Latin labels.
_RU_FIRST.update({ord(c):i+1 for i,c in enumerate(""" _-–—,;:!?.…·'‘’"“”«»()[]{}@*/\\&#%`^+×<=>|~$""")})


@lru_cache(maxsize=1)
def _load():
    import ctypes as c
    try:
        if sys.platform == 'win32':
            # ICU uses the C calling convention. Resolve only in System32.
            lib = c.CDLL('icu.dll', winmode=0x800)
            suffix = ''
        else:
            from ctypes.util import find_library
            import re
            soname = find_library('icui18n')
            if not soname:
                return _fallback
            lib = c.CDLL(soname)
            version = re.search(r'(?:\.so\.|\.)(\d+)', soname)
            suffix = '_'+version[1] if version else ''
        def api(name, restype, *args):
            fun = getattr(lib, name, None) or getattr(lib, name+suffix)
            fun.restype, fun.argtypes = restype, args
            return fun
        op = api('ucol_open', c.c_void_p, c.c_char_p, c.POINTER(c.c_int32))
        close = api('ucol_close', None, c.c_void_p)
        key = api('ucol_getSortKey', c.c_int32, c.c_void_p, c.c_char_p, c.c_int32, c.c_char_p, c.c_int32)
        status = c.c_int32(0)
        collator = op(b'ru', c.byref(status))
        if not collator or status.value > 0:
            return _fallback
    except (AttributeError, OSError):
        return _fallback
    atexit.register(close, collator)
    encoding = 'utf-16-le' if sys.byteorder == 'little' else 'utf-16-be'
    def sort_key(text):
        # An immutable collator may be shared by reader threads.
        raw = text.encode(encoding, 'surrogatepass')
        buf = c.create_string_buffer(len(raw)*2+16)
        n = key(collator, raw, len(raw)//2, buf, len(buf))
        if n > len(buf):
            buf = c.create_string_buffer(n)
            key(collator, raw, len(raw)//2, buf, n)
        return buf.raw[:n]
    return sort_key


def name_key(text):
    return _load()(text)
