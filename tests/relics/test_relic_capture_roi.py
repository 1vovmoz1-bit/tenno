"""Synthetic capture/geometry regressions. Never reads a real desktop or EE.log."""
from contextlib import nullcontext
import queue
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from relic_auto import RelicAutoMonitor, capture_warframe_client
from relic_scanner import DEFAULT_ROI, RewardMatch, reward_countdown_pixels, reward_divider_bounds
from tests.relics.test_relic_opening import reward_frame

SIZES = ((1920,1080), (2560,1440), (3840,2160))


class VirtualClient:
    """Fake ImageGrab at a physical (possibly negative) monitor origin."""
    def __init__(self, frame):
        self.frame=frame
        self.bounds=dict(frame.info['warframe_client'])
        self.calls=[]
        self.full_frames=0
        self.next_frame=None
        self.focus=True

    def grab(self, *, bbox, all_screens):
        self.calls.append(bbox)
        x,y=self.bounds['x'],self.bounds['y']
        cropped=self.frame.crop((bbox[0]-x,bbox[1]-y,bbox[2]-x,bbox[3]-y))
        if cropped.size==self.frame.size:
            self.full_frames+=1
        if self.next_frame is not None:
            self.frame=self.next_frame
            self.next_frame=None
        return cropped

    def bounds_now(self):
        return dict(self.bounds) if self.focus else None


class CaptureROI(unittest.TestCase):
    def capture_fixture(self, client):
        for p in (patch('relic_auto.ctypes.windll', SimpleNamespace(user32=object()), create=True),
                  patch('relic_auto._physical_coordinates', return_value=nullcontext()),
                  patch('relic_auto.warframe_client_bounds', side_effect=client.bounds_now),
                  patch('PIL.ImageGrab.grab', side_effect=client.grab)):
            p.start()
            self.addCleanup(p.stop)

    def monitor(self, client, **kwargs):
        monitor=RelicAutoMonitor(queue.Queue(), foreground=lambda:client.focus,
             catalog_getter=lambda:[{'slug':'fixture'}],roi_getter=lambda:DEFAULT_ROI,
             recognize=lambda *_:[RewardMatch('Fixture','Fixture','fixture')]*4,
             scene_guard=lambda _:False, screen_guard=lambda _:True,
             structured_events=True, **kwargs)
        self.addCleanup(monitor.stop)
        return monitor

    def test_idle_only_small_countdown_probe_at_all_resolutions(self):
        for w,h in SIZES:
            with self.subTest(size=(w,h)):
                frame=Image.new('RGBA',(w,h),(12,17,26,255))
                bounds=dict(x=-4120,y=-170,width=w,height=h)
                frame.info['warframe_client']=bounds
                c=VirtualClient(frame)
                with patch('relic_auto.ctypes.windll', SimpleNamespace(user32=object()), create=True), \
                     patch('relic_auto._physical_coordinates', return_value=nullcontext()), \
                     patch('relic_auto.warframe_client_bounds', side_effect=c.bounds_now), \
                     patch('PIL.ImageGrab.grab', side_effect=c.grab):
                    m=self.monitor(c)
                    self.assertIsNone(m._visual_reward_frame())
                    self.assertEqual(m._visual_refusal,'countdown_missing')
                    self.assertEqual(c.calls,[(bounds['x']+round(w*.47),bounds['y']+round(h*.02),
                        bounds['x']+round(w*.53),bounds['y']+round(h*.12))])
                    self.assertEqual(c.full_frames,0)

    def test_visual_promotion_gets_only_one_full_frame_and_preserves_four_slots(self):
        for w,h in SIZES:
            with self.subTest(size=(w,h)):
                f,_=reward_frame((w,h),count=4)
                c=VirtualClient(f)
                with patch('relic_auto.ctypes.windll', SimpleNamespace(user32=object()), create=True), \
                     patch('relic_auto._physical_coordinates', return_value=nullcontext()), \
                     patch('relic_auto.warframe_client_bounds', side_effect=c.bounds_now), \
                     patch('PIL.ImageGrab.grab', side_effect=c.grab):
                    m=self.monitor(c)
                    promoted=m._visual_reward_frame()
                    self.assertIsNotNone(promoted)
                    self.assertEqual(promoted.size,f.size)
                    self.assertEqual(promoted.info['reward_layout'],reward_divider_bounds(f))
                    self.assertEqual(c.full_frames,1)
                    self.assertEqual(len(c.calls),2)
                    result=m._scan('screen',frame=promoted,visual_confirmed=True)
                    self.assertEqual(result['phase'],'complete')
                    self.assertEqual(len(result['matches']),4)
                    self.assertEqual(result['geometry']['client'],c.bounds)
                    self.assertEqual(c.full_frames,1)
                    m.stop()

    def test_exact_pixel_threshold_uses_full_client_dimensions_and_sample_grid(self):
        from relic_scanner import reward_countdown_box, reward_observation_box
        for w,h in (*SIZES, (1483,745), (2559,1439)):
            with self.subTest(size=(w,h)):
                frame=Image.new('RGBA',(w,h),(12,17,26,255))
                frame.info['warframe_client']=dict(x=-3000,y=111,width=w,height=h)
                box=reward_countdown_box(frame.size)
                points=[(x,y) for y in range(box[1],box[3],2) for x in range(box[0],box[2],2)]
                min_hits=max(8,round(w*h*.000025))
                for x,y in points[:min_hits-1]:
                    frame.putpixel((x,y),(171,171,171,255))
                for expected in (False,True):
                    if expected:
                        frame.putpixel(points[min_hits-1],(171,171,171,255))
                    self.assertIs(reward_countdown_pixels(frame), expected)
                    for region in (box,reward_observation_box(frame.size)):
                        image=frame.crop(region)
                        image.info['warframe_roi']=region
                        self.assertIs(reward_countdown_pixels(image),expected)

    def test_positive_probe_rejects_stale_resize_and_focus_loss(self):
        frame,_=reward_frame()
        blank=Image.new('RGB',frame.size)
        blank.info['warframe_client']=dict(frame.info['warframe_client'])
        for mode in ('timer_gone','resized','unfocused','focus_during_capture','wrong_size'):
            with self.subTest(mode=mode):
                c=VirtualClient(frame)
                self.capture_fixture(c)
                base=c.grab
                def grab(**kwargs):
                    result=base(**kwargs)
                    if len(c.calls)==1:
                        if mode=='timer_gone':c.frame=blank
                        elif mode=='focus_during_capture':c.focus=False
                        elif mode=='wrong_size':return Image.new('RGB',(5,5))
                    return result
                def foreground():
                    if mode=='resized':c.bounds['width']+=2
                    if mode=='unfocused':c.focus=False
                    return c.focus
                m=self.monitor(c)
                m.foreground=foreground
                with patch('PIL.ImageGrab.grab',side_effect=grab):
                    self.assertIsNone(m._visual_reward_frame())
                self.assertEqual(m._visual_refusal,'countdown_missing' if mode=='timer_gone' else 'client_capture_failed')
                self.assertEqual(c.full_frames,1 if mode=='timer_gone' else 0)
                self.assertEqual(len(c.calls),2 if mode=='timer_gone' else 1)
                self.assertTrue(m.events.empty())
                self.doCleanups()

    def test_observer_cropped_layout_and_ink_equal_full_frame_at_all_sizes(self):
        from relic_scanner import reward_observation_box
        for size in (*SIZES, (1483,745)):
            for count in range(1,5):
                with self.subTest(size=size,count=count):
                    frame,_=reward_frame(size,count)
                    layout=reward_divider_bounds(frame)
                    self.assertIsNotNone(layout)
                    box=reward_observation_box(size)
                    sample=frame.crop(box)
                    sample.info['warframe_roi']=box
                    self.assertEqual(reward_divider_bounds(sample),layout)
                    self.assertEqual(RelicAutoMonitor._geometry(sample,layout),
                                     RelicAutoMonitor._geometry(frame,layout))
                    self.assertEqual(RelicAutoMonitor._caption_ink(sample,layout),
                                     RelicAutoMonitor._caption_ink(frame,layout))

    def test_observer_refuses_changed_caption_geometry_or_focus_without_full_frame(self):
        from relic_scanner import reward_observation_box
        frame,_=reward_frame()
        layout=reward_divider_bounds(frame)
        c=VirtualClient(frame)
        self.capture_fixture(c)
        m=self.monitor(c)
        opening=dict(opening_id='first',geometry=m._geometry(frame,layout))
        m._opening=opening
        m._caption_shape=m._caption_ink(frame,layout)
        self.assertTrue(m._still_visible(opening))
        self.assertEqual(len(c.calls),1)
        self.assertEqual(c.full_frames,0)
        changed,_=reward_frame(frame.size,count=3)
        c.frame=changed
        self.assertFalse(m._still_visible(opening))
        # Same countdown, four slots, bounds and divider, entirely different
        # title mask for one physical slot: an old OCR completion is stale.
        c.frame=frame.copy()
        left,right=layout[3][0]
        baseline=layout[2]
        points=[(left+round((right-left)*(.02+col*.022)),
                 baseline-round(frame.height*(.011+row*.004)))
                for row in range(16) for col in range(44)]
        old=m._caption_shape[0]
        self.assertGreaterEqual(old.bit_count(),8)
        for pos,(x,y) in enumerate(points):
            before=bool(old & (1 << (len(points)-1-pos)))
            c.frame.putpixel((x,y),(15,19,26) if before else (205,166,112))
        self.assertEqual(reward_divider_bounds(c.frame),layout)
        self.assertFalse(m._still_visible(opening))
        c.frame=frame
        c.bounds['x']+=25
        self.assertFalse(m._still_visible(opening))
        c.focus=False
        calls=len(c.calls)
        self.assertFalse(m._still_visible(opening))
        self.assertEqual(len(c.calls),calls)
        self.assertEqual(c.full_frames,0)

    def test_injected_full_capture_and_explicit_unsupported_region_fallback(self):
        f,_=reward_frame()
        c=VirtualClient(f)
        for implementation in (None, lambda _: (_ for _ in ()).throw(NotImplementedError())):
            calls=[]
            def full():
                calls.append('full')
                return f
            m=self.monitor(c,capture=full,capture_region=implementation)
            self.assertIs(m._visual_reward_frame(),f)
            self.assertEqual(calls,['full'])
            self.assertIsNone(m.capture_region)

    def test_scene_guard_still_rejects_preselection_after_probe(self):
        f,_=reward_frame()
        c=VirtualClient(f)
        self.capture_fixture(c)
        m=self.monitor(c)
        m.scene_guard=lambda _:True
        promoted=m._visual_reward_frame()
        self.assertIsNotNone(promoted)
        self.assertFalse(m._scan('log',frame=promoted,visual_confirmed=True))
        self.assertEqual(m.events.get_nowait()[1]['reason'],'relic_selection_menu')
        self.assertTrue(m.events.empty())
        self.assertEqual(c.full_frames,1)

    def test_native_capture_calls_cannot_overlap_between_two_observers(self):
        frame,_=reward_frame()
        c=VirtualClient(frame)
        self.capture_fixture(c)
        from relic_scanner import reward_countdown_box
        inside=0
        maximum=0
        entered,release,second_started=threading.Event(),threading.Event(),threading.Event()
        errors=[]
        base=c.grab
        def grab(**kwargs):
            nonlocal inside,maximum
            inside+=1
            maximum=max(maximum,inside)
            try:
                entered.set()
                if not release.wait(1):
                    raise AssertionError('capture released too late')
                return base(**kwargs)
            finally:inside-=1
        def work(second=False):
            if second:second_started.set()
            try:capture_warframe_client(reward_countdown_box)
            except Exception as exc:errors.append(exc)
        with patch('PIL.ImageGrab.grab', side_effect=grab):
            first=threading.Thread(target=work)
            second=threading.Thread(target=work,args=(True,))
            first.start()
            try:
                self.assertTrue(entered.wait(1))
                second.start()
                self.assertTrue(second_started.wait(1))
                # Both threads request capture while the first is in ImageGrab.
                # Even if the second is waiting to run, the lock itself is held.
                from relic_auto import _SCREEN_CAPTURE_LOCK
                self.assertTrue(_SCREEN_CAPTURE_LOCK.locked())
            finally:
                release.set();first.join(2)
                if second.ident is not None:second.join(2)
        self.assertFalse(errors)
        self.assertEqual(maximum,1)
        self.assertEqual(len(c.calls),2)

    def test_window_moves_during_scene_ocr_does_not_start_pending_overlay(self):
        f,_=reward_frame()
        c=VirtualClient(f)
        self.capture_fixture(c)
        m=self.monitor(c)
        promoted=m._visual_reward_frame()
        def scene(_):
            c.bounds['x']+=25
            return False
        m.scene_guard=scene
        self.assertFalse(m._scan('log',frame=promoted,visual_confirmed=True))
        event,payload=m.events.get_nowait()
        self.assertEqual((event,payload['reason']),('relic_auto_rejected','client_capture_failed'))
        self.assertTrue(m.events.empty())

    def test_auto_loop_releases_full_frame_before_waiting_for_overlay_exit(self):
        import gc
        import weakref
        m=RelicAutoMonitor(queue.Queue(),catalog_getter=lambda:[],roi_getter=lambda:DEFAULT_ROI,
                           foreground=lambda:True,structured_events=True)
        m.tail.check=lambda:False
        refs=[]
        m._visual_reward_frame=lambda:Image.new('RGB',(1920,1080))
        def scan(*_,frame,**kwargs):
            refs.append(weakref.ref(frame))
            m._reward_active=True
        m._scan=scan
        ticks=[]
        def wait(_):
            ticks.append(True)
            if len(ticks)==1:
                return False
            gc.collect()
            self.assertIsNone(refs[0]())  # no retained 8 MiB full screen
            return True
        m._stop=SimpleNamespace(wait=wait)
        m._run()
        self.assertEqual(len(refs),1)
