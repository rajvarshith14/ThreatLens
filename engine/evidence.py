import hashlib
import json
import shutil
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

from .store import now


def digest(path):
    with open(path,'rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def register(db,key,path,private=True):
    db.sql('insert into files values(?,?,?,?,?,?,?)', key,path.name,
           str(path.relative_to(db.root)),digest(path),path.stat().st_size,now(),int(private))


def clip(path,frames,channel):
    timestamps = [row[0] for row in frames]
    fps = max(.2,min(60,(len(frames)-1)/max(.001,timestamps[-1]-timestamps[0]))) if len(frames)>1 else 1.
    writer = None
    try:
        for row in frames:
            frame = cv2.imdecode(np.frombuffer(row[channel],dtype=np.uint8),1)
            h,w = frame.shape[:2]
            if writer is None:
                raw = channel==1
                writer = imageio_ffmpeg.write_frames(
                    str(path),(w+w%2,h+h%2),fps=fps,pix_fmt_in='bgr24',
                    codec='libx264rgb' if raw else 'libx264',pix_fmt_out='bgr24' if raw else 'yuv420p',
                    macro_block_size=1,quality=None,output_params=['-preset','ultrafast','-crf','0' if raw else '20','-threads','2'])
                writer.send(None)
            writer.send(cv2.copyMakeBorder(frame,0,h%2,0,w%2,cv2.BORDER_REPLICATE).tobytes())
    finally:
        if writer:
            writer.close()
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.read()[0] or int(cap.get(cv2.CAP_PROP_FRAME_COUNT))!=len(frames):
            raise OSError('Encoded clip failed validation')
    finally:
        cap.release()


class Collector:
    def __init__(self,db,c,source,run):
        self.db,self.c,self.source,self.run = db,c,source,run
        self.buffer = deque()
        self.pending = []
        self.pool = ThreadPoolExecutor(1)
        self.jobs = []
        self.size = 0

    def failed(self,key,message):
        self.db.sql('update incidents set collection=? where id=?','Warning: '+message,key)
        self.db.system(key+' '+message)

    def add(self,frame,t,result):
        entries = []
        for event in result['events']:
            key = uuid.uuid4().hex
            stamp = now()
            metadata = dict(event,id=key,source=self.source,position=t,time=stamp,run=self.run)
            self.db.sql('insert into incidents values(?,?,?,?,?,?,?,?,?,?)',
                        key,stamp,self.source,t,event['category'],event['severity'],
                        json.dumps(metadata),'Possible incident','','Collecting')
            entries.append((metadata,stamp))
        try:
            # Fast lossless buffer for webcam-size frames. Keep PNG compression
            # for large frames or long windows to preserve the pre-event span.
            fast = frame.nbytes * max(1,self.c['pre']+self.c['post']) * 20 < 160*1024**2
            ok,raw = (cv2.imencode('.bmp',frame) if fast else
                      cv2.imencode('.png',frame,[cv2.IMWRITE_PNG_COMPRESSION,1]))
            if not ok:
                raise OSError('Frame encoding failed')
            row = (t,raw.tobytes(),result['annotated'],result['protected'])
        except Exception as e:
            for meta,_ in entries:
                self.failed(meta['id'],'Snapshot and clips: '+str(e))
            for job in self.pending:
                job['errors'].append('Missing frame '+str(t))
            return
        self.buffer.append(row)
        self.size += sum(map(len,row[1:]))
        while len(self.buffer)>1 and (self.buffer[0][0]<t-self.c['pre'] or self.size>96*1024**2):
            self.size -= sum(map(len,self.buffer.popleft()[1:]))
        for job in self.pending:
            job['rows'].append(row)
        for meta,stamp in entries:
            key = meta['id']
            directory = self.db.root/'evidence'/stamp[:4]/stamp[5:7]/stamp[8:10]/key
            job = dict(meta=meta,directory=directory,rows=list(self.buffer),errors=[])
            try:
                directory.mkdir(parents=True)
                if shutil.disk_usage(directory).free < 128*1024**2:
                    raise OSError('Low disk space')
            except OSError as e:
                self.failed(key,'Snapshots, metadata and clips unavailable: '+str(e))
                continue
            for name,data,private in [('snapshot.png',row[1],True),('privacy.jpg',row[3],False)]:
                try:
                    path = directory/name
                    if private and fast:
                        ok,snapshot=cv2.imencode('.png',frame,[cv2.IMWRITE_PNG_COMPRESSION,1])
                        if not ok:
                            raise OSError('PNG encoding failed')
                        data=snapshot.tobytes()
                    path.write_bytes(data)
                    register(self.db,key,path,private)
                except Exception as e:
                    job['errors'].append(name+' '+str(e))
            self.pending.append(job)
        if self.pending:
            total = sum(sum(map(len,r[1:])) for r in self.pending[0]['rows'])
            for job in list(self.pending):
                if t-job['meta']['position']>=self.c['post'] or total>192*1024**2:
                    if total>192*1024**2:
                        job['errors'].append('Clip shortened at memory limit')
                    self.submit(job)

    def submit(self,job):
        self.pending.remove(job)
        for future in list(self.jobs):
            if future.done():
                self.jobs.remove(future)
                future.result()
        if len(self.jobs)>=2:
            self.jobs.pop(0).result()
        self.jobs.append(self.pool.submit(self.save,job))

    def save(self,job):
        meta,directory,rows,errors = (job[k] for k in ('meta','directory','rows','errors'))
        key = meta['id']
        meta['frame_times'] = [r[0] for r in rows]
        for channel,name in enumerate(['metadata.json','original.mp4','annotated.mp4','privacy.mp4']):
            if channel==3 and not self.c['protected']:
                continue
            path = directory/name
            try:
                if channel:
                    clip(path,rows,channel)
                else:
                    path.write_text(json.dumps(meta,indent=2),encoding='utf8')
                register(self.db,key,path,channel!=3)
            except Exception as e:
                errors.append(name+' '+str(e))
        if errors:
            self.failed(key,', '.join(errors))
        else:
            self.db.sql('update incidents set collection=? where id=?',
                        f"Saved {rows[0][0]:.2f}–{rows[-1][0]:.2f}s",key)

    def flush(self,wait=False):
        for job in list(self.pending):
            self.submit(job)
        self.buffer.clear()
        self.size = 0
        if wait:
            self.pool.shutdown()
            for future in self.jobs:
                future.result()
