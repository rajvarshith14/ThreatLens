import json
import math
import sqlite3
import threading
import time
import uuid
from collections import deque

import cv2
from . import LITE
from .store import now
from .capture import LatestCapture

DEFAULTS = dict(camera=0, width=640, size=320, confidence=.4, weapon=.4, stride=1,
                scan_interval=.5,
                device='cpu', overlay=True, boxes=True, labels=True, ids=True,
                blur=True, protected=True, pose=True, zone=False, left=10, top=10,
                right=90, bottom=90, dwell=30, crowd=5, hold=1.0, unattended=45,
                pre=3, post=4, cooldown=10, retention=30, speed=.45, classes='',
                strikes=True,strike_speed=1.65,specialist=True,weapon_hold=.25)
LIMITS = dict(scan_interval=(0,1),strike_speed=(.5,6),weapon_hold=(.05,10),camera=(0,15),width=(320,1920),size=(224,1280),confidence=(.1,.99),
              weapon=(.1,.99),stride=(1,10),dwell=(1,7200),crowd=(1,500),
              hold=(.1,30),unattended=(1,7200),pre=(0,20),post=(0,30),
              cooldown=(1,600),retention=(1,3650),speed=(.01,5),
              **{k:(0,100) for k in ('left','top','right','bottom')})


if LITE:
    DEFAULTS.update(width=480,size=320,pre=1,post=2)


def validate(data):
    c = DEFAULTS | data
    if LITE and (c['size']!=320 or c['device']!='cpu' or c['width']>640):
        raise ValueError('Free mode uses CPU, YOLO size 320, and capture width up to 640.')
    if c.keys() != DEFAULTS.keys() or c['device'] not in ('cpu','0'):
        raise ValueError('Invalid setting or device')
    for k, v in DEFAULTS.items():
        if k in LIMITS:
            lo, hi = LIMITS[k]
            if type(c[k]) not in (int,float) or not lo <= c[k] <= hi or (
                    type(v) is int and int(c[k]) != c[k]):
                raise ValueError(f'{k} must be between {lo} and {hi}')
            c[k] = type(v)(c[k])
        elif type(c[k]) is not type(v):
            raise ValueError('Invalid ' + k)
    if c['left'] >= c['right'] or c['top'] >= c['bottom']:
        raise ValueError('Zone needs positive width and height')
    return c


def camera(index, width):
    for backend in (cv2.CAP_ANY, cv2.CAP_DSHOW):
        cap = cv2.VideoCapture(index, backend)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_BUFFERSIZE,1)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(width * .75))
            if cap.grab():
                return cap
        cap.release()
    raise OSError(f'Camera {index} unavailable. Check camera permissions or close other camera apps.')


class Monitor:
    def __init__(self, db):
        self.db = db
        rows = db.sql('select data from settings where id=1')
        self.config = validate(json.loads(rows[0]['data']) if rows else {})
        self.control = threading.RLock()
        self.worker = self.file = self.jpeg = self.browser = None
        self.preview_changed = threading.Condition()
        self.sequence = 0
        self.state = dict(status='Stopped', live=False, source='', ai='Idle')
        self.last_seen = time.monotonic()

    def stop(self):
        with self.control:
            if self.worker and self.worker.is_alive():
                self.halt.set()
                if self.browser:
                    self.browser.release()
                self.worker.join(12)
                if self.worker.is_alive():
                    raise ValueError('Still releasing the source. Try again shortly.')
            self.jpeg = self.browser = None
            self.state = dict(status='Stopped', live=False, source='', ai='Idle')

    def start(self, live, file=None, browser=None):
        with self.control:
            if not live and not (file or self.file):
                raise ValueError('Choose a video first')
            self.stop()
            if file:
                self.file = file
            source = f"Camera {self.config['camera']}" if live else self.file.name
            self.browser = browser
            if browser:
                source = browser.label
            self.state = dict(status='Connecting', live=live, source=source, ai='Loading',
                              browser=bool(browser),run=uuid.uuid4().hex)
            self.paused = False
            self.seek = None
            self.last_seen = time.monotonic()
            self.halt = threading.Event()
            self.worker = threading.Thread(target=self.run, args=(live, self.state), daemon=True)
            self.worker.start()

    def run(self, live, s):
        cap = evidence = None
        c = self.config
        try:
            from .surveillance_engine import AdvancedEventSurveillanceEngine
            from .evidence import Collector
            cap = self.browser or (camera(c['camera'], c['width']) if live else cv2.VideoCapture(str(self.file)))
            if not self.browser and not cap.isOpened():
                raise OSError('Cannot open video. Check the codec.')
            rate = 0 if live else cap.get(cv2.CAP_PROP_FPS)
            count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) if not live else 0
            if not live and not 0 < rate <= 500:
                raise ValueError('Missing or invalid video frame rate')
            s.update(duration=count/rate if count else 0, status='Connected')
            self.db.system(s['source'] + ' connected')
            if live:
                cap=LatestCapture(cap,self.halt,bool(self.browser))
            engine = AdvancedEventSurveillanceEngine(c)
            s.update(ai='Ready', models=engine.models, classes=engine.classes,runtime=engine.runtime)
            evidence = Collector(self.db, c, s['source'], s['run'])
            ticks = deque(maxlen=30)
            origin = time.monotonic()
            index = frames = 0
            sampled = last_warning = -100
            movements = []
            while not self.halt.is_set():
                if live and time.monotonic() - self.last_seen > 45:
                    self.db.system('Camera stopped after dashboard disconnected')
                    break
                if self.seek is not None:
                    target, self.seek = self.seek, None
                    if not cap.set(cv2.CAP_PROP_POS_FRAMES, int(target*rate)):
                        raise OSError('Video does not support seeking')
                    index = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
                    evidence.flush()
                    engine.reset()
                    ticks.clear()
                    movements.clear()
                    sampled = -100
                elif self.paused:
                    s.update(status='Paused', fps=0)
                    ticks.clear()
                    self.halt.wait(.04)
                    continue
                begin = time.monotonic()
                if live:
                    item=cap.newest()
                    if item is None:
                        continue
                    stamp,frame=item
                    if not frames:
                        origin=stamp
                    if index % c['stride']:
                        index+=1
                        continue
                    ok=True
                elif index % c['stride']:
                    ok, frame = cap.grab(), None
                else:
                    ok, frame = cap.read()
                if not ok:
                    if self.halt.is_set():
                        break
                    if live or not frames or index < count-1:
                        raise OSError('Camera disconnected' if live else 'Video read failure')
                    s.update(status='Ended')
                    break
                t = stamp-origin if live else index/rate
                index += 1
                if frame is None:
                    continue
                frames += 1
                display = self.config
                result = engine.process_frame(frame, t, display,live=live)
                if live:
                    s.update(capture_fps=cap.rate,dropped=cap.dropped,
                             age_ms=round(1000*(time.monotonic()-stamp)))
                with self.preview_changed:
                    self.jpeg = (result['preview'], result['protected'], display['blur'])
                    self.sequence += 1
                    self.preview_changed.notify_all()
                ticks.append(time.monotonic())
                fps = round((len(ticks)-1)/max(.001,ticks[-1]-ticks[0]),1)
                h,w = frame.shape[:2]
                s.update(status='Running', fps=fps, position=t, resolution=f'{w} x {h}',
                         frames=frames, **result['stats'])
                evidence.add(frame, t, result)
                movements.extend(result['paths'])
                if t-sampled >= 1:
                    self.db.sql('insert into samples values(?,?,?,?,?,?,?,?,?)', now(),s['source'],t,
                                s['people'],s['objects'],fps,s['latency'],s['density'],json.dumps(movements))
                    sampled = t
                    movements.clear()
                    if len(ticks)>6 and fps<4 and t-last_warning>60:
                        self.db.system(f"Low analysis rate {fps} FPS on {s['source']}")
                        last_warning = t
                if not live:
                    self.halt.wait(max(0, c['stride']/rate - (time.monotonic()-begin)))
        except Exception as e:
            s.update(status='Error', error=str(e), ai='Stopped')
            try:
                self.db.system(str(e))
            except sqlite3.Error:
                s['error'] = 'Database unavailable. ' + str(e)
        finally:
            if cap is not None:
                cap.release()
            if s['status'] not in ('Error','Ended'):
                s.update(status='Stopped')
            if live or s['status']=='Error':
                self.jpeg = None
            with self.preview_changed:
                self.preview_changed.notify_all()
            s.update(fps=0, ai='Idle' if s['status']!='Error' else 'Stopped')
            try:
                if evidence:
                    evidence.flush(wait=True)
                self.db.system(s['source'] + ' released')
            except Exception as e:
                s.update(status='Error',error='Finalization failed. '+str(e))



