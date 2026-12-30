"""Offline baseline/candidate capture benchmark with synthetic PIL image buffers.

Uses real visual/observer guards and mock native ImageGrab. Reports returned
decoded image-byte equivalents, not Windows capture peak or user-process RSS.
"""
import argparse
from contextlib import ExitStack, nullcontext
from pathlib import Path
from statistics import median
import queue
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source-root', type=Path, default=Path(__file__).resolve().parents[1])
parser.add_argument('--mode', choices=('RGB','RGBA'), default='RGBA')
args=parser.parse_args()
sys.path.insert(0,str(args.source_root.resolve()))

from PIL import Image
from relic_auto import RelicAutoMonitor
from relic_scanner import DEFAULT_ROI, reward_divider_bounds
if (args.source_root / 'tests/relics/test_relic_opening.py').is_file():
    from tests.relics.test_relic_opening import reward_frame
else:  # Historical benchmark baselines predating the test layout migration.
    from test_relic_opening import reward_frame


def measure(scene, frame, iterations=10):
    bounds=frame.info['warframe_client']
    w,h=frame.size
    rows=[]
    channels=len(frame.getbands())
    capture_sizes=[]
    def grab(*,bbox,all_screens):
        x,y=bounds['x'],bounds['y']
        cropped=frame.crop((bbox[0]-x,bbox[1]-y,bbox[2]-x,bbox[3]-y))
        capture_sizes.append(cropped.size)
        return cropped
    with ExitStack() as stack:
        stack.enter_context(patch('relic_auto.ctypes.windll',SimpleNamespace(user32=object()),create=True))
        stack.enter_context(patch('relic_auto._physical_coordinates',return_value=nullcontext()))
        stack.enter_context(patch('relic_auto.warframe_client_bounds',side_effect=lambda:dict(bounds)))
        stack.enter_context(patch('PIL.ImageGrab.grab',side_effect=grab))
        monitor=RelicAutoMonitor(queue.Queue(),catalog_getter=lambda:[],roi_getter=lambda:DEFAULT_ROI,
                                  foreground=lambda:True,structured_events=True)
        layout=reward_divider_bounds(frame) if scene=='observer' else None
        if scene=='observer':
            opening={'geometry':monitor._geometry(frame,layout)}
            monitor._opening=opening
            monitor._caption_shape=monitor._caption_ink(frame,layout)
        for _ in range(iterations+1):
            capture_sizes.clear()
            before=time.perf_counter()
            result=monitor._still_visible(opening) if scene=='observer' else monitor._visual_reward_frame()
            elapsed=(time.perf_counter()-before)*1000
            assert bool(result)==(scene!='idle')
            rows.append((len(capture_sizes),capture_sizes.count((w,h)),
                         sum(a*b*channels for a,b in capture_sizes),elapsed))
            del result
        print(f'{w}x{h} {args.mode} {scene}: calls={rows[-1][0]} full={rows[-1][1]} '
              f'decoded_bytes={rows[-1][2]} median_ms={median(r[-1] for r in rows[1:]):.2f}')


for size in ((1920,1080),(2560,1440),(3840,2160)):
    reward,_=reward_frame(size,count=4)
    if args.mode!='RGB':
        reward=reward.convert(args.mode)
    idle=Image.new(args.mode,size,(12,17,26,255) if args.mode=='RGBA' else (12,17,26))
    idle.info['warframe_client']=reward.info['warframe_client']
    measure('idle',idle)
    measure('promotion',reward)
    measure('observer',reward)
