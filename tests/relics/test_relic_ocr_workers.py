"""OCR capacity, failure and ordering regressions, without touching the game."""
import os
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image, ImageDraw

import relic_scanner as scanner
from relic_auto import reward_timer_visible, relic_selection_menu_visible


class OCRWorkerTests(unittest.TestCase):
    def test_auto_worker_limit_uses_available_memory_cpu_and_safe_fallback(self):
        gib = 1024**3
        with patch.dict(os.environ, {'TENNO_OCR_WORKERS':'invalid'}), \
             patch('os.cpu_count', return_value=16) as cpu, \
             patch('psutil.virtual_memory', return_value=SimpleNamespace(available=24*gib,total=64*gib)) as ram:
            self.assertEqual(scanner.ocr_worker_limit(),4)
            cpu.return_value=4
            self.assertEqual(scanner.ocr_worker_limit(),2)
            cpu.return_value=16
            ram.return_value.available=8*gib  # only an eighth of installed RAM remains
            self.assertEqual(scanner.ocr_worker_limit(),2)
            ram.return_value.total=16*gib
            self.assertEqual(scanner.ocr_worker_limit(),4)
            ram.return_value.available=2*gib
            self.assertEqual(scanner.ocr_worker_limit(),2)
            ram.side_effect=OSError('unavailable')
            self.assertEqual(scanner.ocr_worker_limit(),2)
        for override in ('2','4'):
            with patch.dict(os.environ, {'TENNO_OCR_WORKERS':override}):
                self.assertEqual(scanner.ocr_worker_limit(),int(override))

    def test_process_admission_is_shared_and_releases_permit_on_timeout(self):
        # Independent overlapping scan/guard invocations must not exceed the
        # budget, even if an old monitor is still winding down.
        for limit in (2,4):
            with self.subTest(limit=limit), patch.dict(os.environ, {'TENNO_OCR_WORKERS':str(limit)}):
                lock=threading.Lock()
                active=peak=0
                first_wave=threading.Barrier(limit)
                def call(i):
                    nonlocal active,peak
                    with scanner.ocr_process_slot():
                        with lock:
                            active+=1
                            peak=max(peak,active)
                        try:
                            if i < limit:
                                first_wave.wait(timeout=2)
                            time.sleep(.015)
                            if i % 2:
                                raise RuntimeError('Tesseract process timeout')
                        finally:
                            with lock:
                                active-=1
                with ThreadPoolExecutor(max_workers=8) as pool:
                    jobs=[pool.submit(call,i) for i in range(8)]
                    for i,job in enumerate(jobs):
                        if i%2:
                            with self.assertRaisesRegex(RuntimeError,'timeout'):
                                job.result(timeout=3)
                        else:
                            job.result(timeout=3)
                self.assertEqual(peak,limit)
                self.assertEqual(scanner._ocr_active,0)

    def test_four_to_two_pressure_change_preserves_active_but_delays_new_child(self):
        with patch.object(scanner,'ocr_worker_limit', return_value=4) as budget:
            # Occupy all permits, as if four OCR children were already running.
            with scanner.ocr_process_slot(), scanner.ocr_process_slot(), scanner.ocr_process_slot():
                budget.return_value=2
                started=threading.Event()
                ready=threading.Event()
                def work():
                    started.set()
                    with scanner.ocr_process_slot():
                        ready.set()
                thread=threading.Thread(target=work,daemon=True)
                thread.start()
                self.assertTrue(started.wait(2))
                self.assertFalse(ready.wait(.03))
            self.assertTrue(ready.wait(2))
            thread.join(2)
            self.assertEqual(scanner._ocr_active,0)

    def test_slot_order_concurrency_and_partial_failure_at_all_slot_counts(self):
        image = Image.new('RGB',(800,600))
        names=['Braton Prime Barrel','Lex Prime Barrel','Paris Prime Grip','Soma Prime Barrel']
        catalog=[{'slug':str(i),'i18n':{'en':{'name':name}}} for i,name in enumerate(names)]
        # Each crop carries the marker of its physical slot.
        for i in range(4):
            image.putpixel((i*100,200),(i,0,0))
        for mode in ('2','4'):
            for count in range(1,5):
                with self.subTest(mode=mode,count=count), patch.dict(os.environ,{'TENNO_OCR_WORKERS':mode}):
                    lock=threading.Lock()
                    peak=active=0
                    boxes=[(i*100,200,(i+1)*100,240) for i in range(count)]
                    first_wave=threading.Barrier(min(count,int(mode)))
                    def reader(crop):
                        nonlocal active,peak
                        i=crop.getpixel((0,0))[0]
                        with lock:
                            active+=1
                            peak=max(peak,active)
                        try:
                            if i < min(count,int(mode)):
                                first_wave.wait(2)
                            # deliberately finish later slots before earlier ones
                            time.sleep((4-i)*.005)
                            if i==1:
                                raise RuntimeError('OCR timeout')
                            return names[i]
                        finally:
                            with lock:
                                active-=1
                    with patch.object(scanner,'reward_caption_band',return_value=(200,240)), \
                         patch.object(scanner,'reward_slot_bounds',return_value=boxes):
                        rows=scanner.recognize_reward_slots(image,catalog,divider=(0,0,270,[]),slot_reader=reader)
                        self.assertEqual([x.slug for x in rows],[str(i) if i!=1 else '' for i in range(count)])
                        self.assertEqual(peak,min(count,int(mode)))
                        with self.assertRaisesRegex(RuntimeError,'OCR недоступен'):
                            scanner.recognize_reward_slots(image,catalog,divider=(0,0,270,[]),
                                slot_reader=lambda _: (_ for _ in ()).throw(RuntimeError('timeout')))

    def test_all_tesseract_entrypoints_share_limit_and_release_after_error(self):
        import pytesseract
        image=Image.new('RGB',(1600,900),(12,18,24))
        ImageDraw.Draw(image).rectangle((340,350,380,375),fill=(205,166,112))
        slot=image.crop((320,340,500,400))
        hits=[]
        def unavailable(*args,**kwargs):
            self.assertGreater(scanner._ocr_active,0)
            hits.append(kwargs.get('lang'))
            raise RuntimeError('Tesseract process timeout')
        with patch.object(scanner,'locate_tesseract',return_value='mock'), \
             patch.object(pytesseract,'image_to_string',side_effect=unavailable), \
             patch.object(pytesseract,'image_to_data',side_effect=unavailable):
            for reader,frame in ((scanner.read_reward_slot,slot),
                                 (scanner.ocr_strings_quick,slot),
                                 (scanner.ocr_strings,slot),
                                 (scanner.read_reward_caption_words,image),
                                 (reward_timer_visible,image),
                                 (relic_selection_menu_visible,image)):
                with self.subTest(reader=reader.__name__),self.assertRaises(RuntimeError):
                    reader(frame)
                self.assertEqual(scanner._ocr_active,0)
        self.assertEqual(hits,['eng+rus','eng+rus','rus+eng','rus+eng','eng','rus+eng'])

    def test_quick_fallback_only_retries_unresolved_and_preserves_known_slot(self):
        # The manual custom ROI retains the previous two-worker/fallback logic.
        image=Image.new('RGB',(800,600))
        crops=[object() for _ in range(4)]
        names=['Braton Prime Barrel','Lex Prime Barrel','Paris Prime Grip','Soma Prime Barrel']
        catalog=[{'slug':str(i),'i18n':{'en':{'name':name}}} for i,name in enumerate(names)]
        seen=[]
        def alternative(crop,*,invert=True):
            i=crops.index(crop)
            seen.append(i)
            if i==2:
                raise RuntimeError('OCR timeout')
            return [names[i]]
        # Pass default function identity as production fallback does. A stub
        # quick reader returns one correct match, two empty, and a timed-out slot.
        def first(crop):
            i=crops.index(crop)
            if i==3:
                raise RuntimeError('OCR timeout')
            return [names[0]] if i==0 else []
        def read(crop,*,invert=True):
            return first(crop) if invert else alternative(crop,invert=False)
        with patch.object(scanner,'crop_reward_slots',return_value=crops), \
             patch.object(scanner,'ocr_strings_quick',read):
            results=scanner.recognize_rewards_quick(image,catalog,ocr_func=read,fallback=True)
        self.assertEqual([r.slug for r in results],['0','1','','3'])
        self.assertEqual(sorted(seen),[1,2,3])

    def test_real_bilingual_slots_are_identical_in_two_and_four_worker_modes(self):
        from tests.relics.test_relic_opening import reward_frame
        try:
            scanner.verify_ocr_runtime()
        except RuntimeError as exc:
            self.skipTest(str(exc))
        item_defs=[('soma','Soma Prime Barrel','Сома Прайм: Ствол'),
                   ('rhino','Rhino Prime Blueprint','Рино Прайм: Чертёж')]
        catalog=[{'slug':slug,'i18n':{'en':{'name':en},'ru':{'name':ru}}}
                 for slug,en,ru in item_defs]
        image,_=reward_frame(labels=['Soma Prime\nBarrel','Рино Прайм:\nЧертёж',
                                    'Rhino Prime\nBlueprint','Сома Прайм:\nСтвол'])
        observed=[]
        for mode in ('2','4'):
            with patch.dict(os.environ, {'TENNO_OCR_WORKERS':mode}):
                observed.append(scanner.recognize_reward_slots(image,catalog))
        self.assertEqual(observed[0],observed[1])
        self.assertEqual([x.slug for x in observed[0]],['soma','rhino','rhino','soma'])
