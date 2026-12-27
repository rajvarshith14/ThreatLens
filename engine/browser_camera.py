"""Single-producer browser capture, keeping only the newest waiting frame."""
from io import BytesIO
import secrets
import threading
import time

import cv2
import numpy as np
from PIL import Image

MAX_BYTES = 1024 * 1024
TIMEOUT = 15


class BrowserCamera:
    def __init__(self, owner, label):
        self.owner = owner
        self.label = label
        self.key = secrets.token_urlsafe(32)
        self.available = threading.Condition()
        self.closed = False
        self.pending = None
        self.shape = None
        self.last = time.monotonic()

    def push(self, data):
        if not data or len(data)>MAX_BYTES:
            raise ValueError('Camera frame must be under 1 MiB')
        try:
            with Image.open(BytesIO(data), formats=['JPEG']) as image:
                if min(image.size)<32 or max(image.size)>1280:
                    raise ValueError('Invalid camera dimensions')
                size = image.size
        except (OSError, Image.DecompressionBombError) as exc:
            raise ValueError('Invalid camera JPEG') from exc
        with self.available:
            if self.closed:
                raise ValueError('Camera stopped')
            if self.shape and self.shape != size:
                raise ValueError('Camera size changed. Please restart capture.')
            self.shape = size
            self.pending = data
            self.last = time.monotonic()
            self.available.notify()

    def read(self):
        with self.available:
            while not self.closed and self.pending is None:
                remaining = TIMEOUT - (time.monotonic()-self.last)
                if remaining<=0:
                    raise OSError('Browser camera timed out. Keep the camera page open and restart.')
                self.available.wait(remaining)
            if self.closed:
                return False,None
            data,self.pending = self.pending,None
        frame = cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
        return frame is not None,frame

    def grab(self):
        return self.read()[0]

    def release(self):
        with self.available:
            self.pending = None
            self.closed = True
            self.available.notify_all()
