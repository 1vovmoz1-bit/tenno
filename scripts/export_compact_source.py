"""Reproducible source-only ZIP. Run: python scripts/export_compact_source.py"""
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT.parent / (ROOT.name + '_EXPORT.zip')
SKIP = {'node_modules', 'backend_dist', '_pybuild', 'release', 'release_stage', 'dist',
        'build_logs', '__pycache__', '.pytest_cache', '.git', '.venv', 'venv',
        'tmp', 'temp', 'cache', '.cache', 'test-results'}
IGNORE_SUFFIX = {'.pyc', '.pyo', '.log', '.tmp', '.part', '.bak'}
def include(path):
    parts = path.relative_to(ROOT).parts
    if any(p in SKIP for p in parts): return False
    return path.suffix.lower() not in IGNORE_SUFFIX
with zipfile.ZipFile(OUT, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9, allowZip64=True) as z:
    for file in sorted(ROOT.rglob('*')):
        if file.is_file() and include(file):
            z.write(file, file.relative_to(ROOT))
print('Source ZIP:', OUT)
print('Size (MiB):', round(OUT.stat().st_size/1048576, 2))
