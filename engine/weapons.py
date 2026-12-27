"""Specialist image detector. It cannot distinguish a photograph from a physical object."""
import hashlib
from threading import Lock
import cv2
import numpy as np
from . import ROOT,CPU_THREADS

NAME='tinylens.onnx'
SHA='dee9596d514c7ccfe3f5af7e08d4155bd309802479415bf65dee0d8f7a895afa'
LABELS={0:'gun',1:'knife'}


def overlap(a,b):
    x,y,r,d=a
    i,j,k,l=b
    shared=max(0,min(r,k)-max(x,i))*max(0,min(d,l)-max(y,j))
    return shared/max(1,min((r-x)*(d-y),(k-i)*(l-j)))


class Weapons:
    lock=Lock()
    net=None

    def __init__(self):
        with self.lock:
            if Weapons.net is None:
                Weapons.net=self.load()
        self.reset()

    def load(self):
        path=ROOT/NAME
        with path.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=SHA:
                raise ValueError('Unexpected tinylens.onnx file. Restore the supplied model.')
        import onnxruntime as ort
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=CPU_THREADS
        opts.add_session_config_entry('session.intra_op.allow_spinning','0')
        opts.inter_op_num_threads=1
        opts.enable_cpu_mem_arena=False
        return ort.InferenceSession(str(path),opts,providers=['CPUExecutionProvider'])

    def reset(self):
        self.previous={}
        self.counter=0

    def predict(self,frame,threshold):
        h,w=frame.shape[:2]
        rgb=cv2.dnn.blobFromImage(frame,1/255,(640,640),swapRB=True)
        with self.lock:
            scores,boxes=self.net.run(['scores','boxes'],{'pixel_values':rgb})
        out=[]
        for i in scores[0].max(1).argsort()[::-1]:
            label=int(scores[0,i].argmax())
            score=float(scores[0,i,label])
            if score<threshold:
                break
            a,b,c,d=boxes[0,i]
            box=(max(0,int((a-c/2)*w)),max(0,int((b-d/2)*h)),
                 min(w,int((a+c/2)*w)),min(h,int((b+d/2)*h)))
            if box[2]<=box[0] or box[3]<=box[1] or any(overlap(box,o['box'])>.75 for o in out):
                continue
            out.append(dict(name=LABELS[label],model=NAME,confidence=score,box=box,id=''))
        return out

    def merge(self,frame,t,tracks,c,wanted):
        self.previous={k:v for k,v in self.previous.items() if t-v[0]<1.5}
        found=self.predict(frame,c['weapon'])
        used=set()
        for obj in found:
            if wanted and obj['name'] not in wanted:
                continue
            # Resolve overlapping general labels only with a positive specialist prediction.
            tracks[:]=[o for o in tracks if not (o['name'] in ('scissors','knife','gun') and
                       overlap(o['box'],obj['box'])>.5)]
            matches=[(overlap(obj['box'],old['box']),key) for key,(_,old) in self.previous.items()
                     if key not in used and old['name']==obj['name']]
            score,key=max(matches,default=(0,''))
            if score<.25:
                self.counter+=1
                key=f'W{self.counter}'
            used.add(key)
            obj['id']=key
            self.previous[key]=(t,obj)
            tracks.append(obj)
