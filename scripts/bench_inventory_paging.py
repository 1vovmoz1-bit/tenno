"""Offline apples-to-apples inventory benchmark. Set --source-root to compare old and new worktrees."""
import argparse
import gc
import json
from pathlib import Path
import statistics
import sys
import threading
import time
import tracemalloc

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source-root', type=Path, default=Path(__file__).resolve().parents[1])
parser.add_argument('--chars', type=int, default=240, choices=(0, 120, 240))
args = parser.parse_args()
sys.path.insert(0, str(args.source_root.resolve()))
from electron_bridge import Engine
from core import Item

e = Engine.__new__(Engine)  # No workers, authenticated clients, sockets or sync.
e.snapshot = e._art_index_source = None
e.market_by_slug, e.market_by_id = {}, {}
e.lock = threading.RLock()
e.state = lambda: {}
e.items = [Item('fake-'+str(i), 'Upgrades', '/Lotus/Mods/Test'+str(i), 1, rank=1,
                slug='test_'+str(i), market_id='id_'+str(i), name='Тестовый мод '+str(i),
                tradable=True) for i in range(4000)]
e.metadata = {x.game_ref.lower(): dict(name=x.name, category='Mods', rarity='Rare',
              imageName='test'+str(i)+'.png', description_ru='я'*args.chars) for i,x in enumerate(e.items)}
paged = hasattr(e, '_inventory_changed')


def emit(value):
    return json.dumps(value, ensure_ascii=True, separators=(',', ':')) + '\n'


def refresh():
    payload = e._inventory_changed() if paged else e.inventory()
    return emit({'event':'public_cache','value':{'inventory':payload}})


calls = {'public_cache': refresh, 'inventory': lambda: emit({'id':1,'ok':True,'data':e.inventory()})}
if paged:
    calls['summary'] = lambda: emit({'id':1,'ok':True,'data':e.inventory({'summary_only':True})})
for name, build in calls.items():
    gc.collect()
    tracemalloc.start()
    wire = build()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    timings = []
    for _ in range(5):
        start = time.perf_counter()
        build()
        timings.append((time.perf_counter()-start)*1000)
    print(f'{name}: bytes={len(wire)} traced_peak_MiB={peak/2**20:.3f} warm_median_ms={statistics.median(timings):.2f}')
