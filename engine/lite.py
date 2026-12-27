"""Low-memory CPU backend for the two fixed-size YOLOv8 ONNX exports."""
import json
import cv2
import numpy as np
from . import ROOT,CPU_THREADS


class LiteDetector:
    def __init__(self, config):
        import onnxruntime as ort
        cv2.setNumThreads(1)
        self.classes = json.loads((ROOT/'engine/classes.json').read_text())
        if not config['pose']:
            self.classes.pop('yolov8n-pose.onnx')
        # Pose inference depends on person detections, regardless of JSON key order.
        options=ort.SessionOptions()
        options.intra_op_num_threads=CPU_THREADS
        options.add_session_config_entry('session.intra_op.allow_spinning','0')
        options.inter_op_num_threads=1
        self.networks = {
            name:ort.InferenceSession(str(ROOT/name),options,providers=['CPUExecutionProvider'])
            for name in sorted(self.classes,key=lambda n:'pose' in n)
        }
        self.reset()

    def reset(self):
        self.previous = {}
        self.counter = 0

    def match(self, label, box, t, used):
        # Greedy one-to-one overlap matching. Expire unseen boxes after one second.
        x,y,r,b = box
        best, key = .25, None
        for k,(other,(a,d,e,f),_) in self.previous.items():
            if other!=label or k in used:
                continue
            overlap = max(0,min(e,r)-max(a,x))*max(0,min(f,b)-max(d,y))
            iou = overlap/max(1,(r-x)*(b-y)+(e-a)*(f-d)-overlap)
            if iou>best:
                best,key = iou,k
        if key is None:
            self.counter += 1
            key = str(self.counter)
        used.add(key)
        self.previous[key] = (label,box,t)
        return key

    def predict(self,frame,t,c,wanted,weapons):
        h,w = frame.shape[:2]
        scale = 320/max(w,h)
        sw,sh = max(1,round(w*scale)),max(1,round(h*scale))
        left,top = (320-sw)//2,(320-sh)//2
        image = np.full((320,320,3),114,np.uint8)
        image[top:top+sh,left:left+sw] = cv2.resize(frame,(sw,sh))
        blob = cv2.dnn.blobFromImage(image,1/255,swapRB=True)
        tracks,masks,poses = [],[],[]
        used=set()
        self.previous={k:v for k,v in self.previous.items() if t-v[2]<1}
        for name,net in self.networks.items():
            pose = 'pose' in name
            if pose and not any(obj['name']=='person' for obj in tracks):
                continue
            rows=net.run(None,{'images':blob})[0][0].T
            scores=rows[:,4:5 if pose else 84]
            threshold=.25 if pose else min(c['confidence'],c['weapon'])
            candidates=np.where(scores.max(1)>=threshold)[0]
            if not len(candidates):
                continue
            rows=rows[candidates]
            scores=scores[candidates]
            ids=scores.argmax(1)
            confidence=scores.max(1)
            boxes=rows[:,:4].copy()
            boxes[:,:2]-=boxes[:,2:]*.5
            keep=cv2.dnn.NMSBoxesBatched(boxes.tolist(),confidence.tolist(),ids.tolist(),threshold,.6)
            for i in keep:
                x,y,bw,bh=boxes[i]
                x1,y1=max(0,int((x-left)/scale)),max(0,int((y-top)/scale))
                x2,y2=min(w,int((x+bw-left)/scale)),min(h,int((y+bh-top)/scale))
                if x2<=x1 or y2<=y1:
                    continue
                box=(x1,y1,x2,y2)
                if pose:
                    kp=rows[i,5:].reshape(17,3).copy()
                    kp[:,:2]=(kp[:,:2]-[left,top])/scale
                    poses.append((box,kp))
                    continue
                label=self.classes[name][ids[i]]
                if label=='person':
                    masks.append((x1,y1,x2,y1+int(.38*(y2-y1)) if y2-y1>x2-x1 else y2))
                if wanted and label not in wanted:
                    continue
                if confidence[i]<(c['weapon'] if label in weapons else c['confidence']):
                    continue
                key=self.match(label,box,t,used)
                tracks.append(dict(name=label,id=key,box=box,confidence=float(confidence[i]),model=name))
        return tracks,masks,poses
