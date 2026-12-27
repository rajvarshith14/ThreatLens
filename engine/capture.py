"""One camera reader per live source. Never accumulate a FIFO of old frames."""
import threading
import time
from collections import deque


class LatestCapture:
    def __init__(self, source, halt, browser=False):
        self.source=source
        self.halt=halt
        self.browser=browser
        self.changed=threading.Condition()
        self.pending=None
        self.error=None
        self.closing=threading.Event()
        self.dropped=0
        self.frames=0
        self.rate=0.
        self.thread=threading.Thread(target=self._read,name='camera-reader',daemon=True)
        self.thread.start()

    def _read(self):
        ticks=deque(maxlen=45)
        try:
            while not self.closing.is_set() and not self.halt.is_set():
                ok,frame=self.source.read()
                if not ok or frame is None:
                    raise OSError('Camera disconnected')
                stamp=time.monotonic()
                ticks.append(stamp)
                with self.changed:
                    if self.pending is not None:
                        self.dropped+=1
                    self.frames+=1
                    self.rate=round((len(ticks)-1)/max(.001,stamp-ticks[0]),1)
                    self.pending=(stamp,frame)
                    self.changed.notify_all()
        except Exception as exc:
            self.error=exc
        finally:
            try:
                self.source.release()
            finally:
                with self.changed:
                    self.changed.notify_all()

    def newest(self,timeout=1):
        with self.changed:
            self.changed.wait_for(lambda:self.error or self.pending is not None or self.halt.is_set(),timeout)
            if self.halt.is_set():
                return None
            if self.error:
                raise self.error
            item,self.pending=self.pending,None
            return item

    def release(self):
        self.closing.set()
        if self.browser:
            self.source.release()  # unblock the condition in BrowserCamera.read
        # Only the owner thread releases native video backends, never during a read.
        self.thread.join()
