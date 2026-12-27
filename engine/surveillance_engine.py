"""Local model inference, tracking, redaction and display."""
import time
import cv2
from . import ROOT,LITE
from .rules import Rules
from .weapons import Weapons, NAME


class BoxSmoother:
    """Smooth display coordinates only. Keep masks, rule inputs and evidence exact."""
    def __init__(self):
        self.history={}

    def apply(self,tracks,t):
        out=[]
        current={}
        for obj in tracks:
            key=(obj['model'],obj['name'],obj['id'])
            box=obj['box']
            if obj['id'] and key in self.history:
                then,old=self.history[key]
                dt=t-then
                if 0<dt<.4:
                    alpha=min(.9,max(.45,dt/.14))
                    box=tuple(round(a+alpha*(b-a)) for a,b in zip(old,box))
            current[key]=(t,box)
            out.append(dict(obj,box=box))
        self.history=current
        return out


def one_result(generator):
    result=next(generator)
    # Finish the one-frame iterator so Ultralytics can run its end callbacks.
    next(generator,None)
    return result


def jpeg(image):
    ok, data = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 91])
    if not ok:
        raise OSError('JPEG encoding failed')
    return data.tobytes()


def mask(frame, rectangles):
    output = frame.copy()
    for x,y,r,b in rectangles:
        roi = output[max(y,0):b,max(x,0):r]
        if roi.size:
            small = cv2.resize(roi,(5,5),interpolation=cv2.INTER_AREA)
            roi[:] = cv2.resize(cv2.GaussianBlur(small,(3,3),0),roi.shape[1::-1])
    return output


def draw(frame, tracks, c):
    out = frame.copy()
    if not c['overlay']:
        return out
    h,w = frame.shape[:2]
    if c['zone']:
        cv2.rectangle(out,(w*c['left']//100,h*c['top']//100),
                      (w*c['right']//100,h*c['bottom']//100),(50,189,255),2)
    for obj in tracks:
        x,y,r,b = obj['box']
        color = (190,228,80) if obj['name']=='person' else (255,170,90)
        if c['boxes']:
            cv2.rectangle(out,(x,y),(r,b),color,2)
        label = f"{obj['name']} {obj['confidence']:.0%}" if c['labels'] else ''
        if c['ids'] and obj['id']:
            label += ' #' + obj['id']
        if label:
            top = max(20,y)
            width = cv2.getTextSize(label,0,.48,1)[0][0]+8
            x = max(0,min(x,w-width))
            cv2.rectangle(out,(x,top-20),(x+width,top),color,-1)
            cv2.putText(out,label,(x+3,top-5),0,.48,(10,18,24),1,cv2.LINE_AA)
    return out


class AdvancedEventSurveillanceEngine:
    def __init__(self, config):
        self.config = config
        self.specialist = Weapons() if config['specialist'] and (ROOT/NAME).is_file() else None
        self.networks = {}
        self.face = cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml')
        if self.face.empty():
            raise RuntimeError('Face cascade unavailable')
        self.onnx=LITE or (config['size']==320 and config['device']=='cpu' and
            all((ROOT/f).is_file() for f in ('yolov8n.onnx','yolov8n-pose.onnx')) and
            not any((ROOT/f).exists() for f in ('custom.pt','weapon_model.pt')))
        if self.onnx:
            self.runtime='ONNX CPU · 320'
            from .lite import LiteDetector
            self.lite = LiteDetector(config)
            self.classes = self.lite.classes
            self.models = {name:'YOLOv8 ONNX 320, opset 12' for name in self.classes}
            self.reset()
            return
        import torch
        from ultralytics import YOLO
        self.half=config['device']!='cpu' and torch.cuda.is_available()
        if config['device']!='cpu' and not self.half:
            raise ValueError('CUDA unavailable. Select CPU in System settings.')
        self.runtime='CUDA FP16' if self.half else 'PyTorch CPU'
        if config['device']=='cpu':
            torch.set_num_threads(min(4,torch.get_num_threads()))
        self.models = {}
        self.networks = {}
        for name in ('yolov8n.pt','weapon_model.pt','custom.pt','yolov8n-pose.pt'):
            path = ROOT/name
            if not path.exists():
                if name=='yolov8n.pt':
                    raise FileNotFoundError('Model unavailable: '+name)
                continue
            if 'pose' in name and not config['pose']:
                continue
            model = YOLO(str(path))
            if model.task != ('pose' if 'pose' in name else 'detect'):
                raise ValueError('Incorrect model task for '+name)
            self.networks[name] = model
            self.models[name] = str((model.ckpt or {}).get('version','unknown'))
        self.classes = {name:list(m.names.values()) for name,m in self.networks.items()}
        self.reset()

    def reset(self):
        self.rules = Rules(self.config)
        self.smoother=BoxSmoother()
        self.next_scan=0
        if self.specialist:
            self.specialist.reset()
            self.classes[NAME]=['gun','knife']
            self.models[NAME]='tinylens/weapon-detector-small fdc931a INT8'
        if self.onnx:
            self.lite.reset()
        for net in self.networks.values():
            for tracker in getattr(net.predictor, 'trackers', []):
                tracker.reset()

    def process_frame(self, frame, t, display, *, live=False):
        c = self.config
        options = dict(imgsz=c['size'],device=c['device'],verbose=False,stream=True,
                       stream_buffer=False,half=getattr(self,'half',False))
        start = time.perf_counter()
        h,w = frame.shape[:2]
        tracks, masks, poses = [], [], []
        wanted = {k.strip().lower() for k in c['classes'].split(',') if k.strip()}
        if self.onnx:
            tracks,masks,poses = self.lite.predict(frame,t,c,wanted,Rules.weapons)
        for i,(name,net) in enumerate(self.networks.items()):
            if net.task=='pose':
                if any(o['name']=='person' for o in tracks):
                    result = one_result(net(frame,**options))
                    if result.keypoints is not None:
                        poses = list(zip(result.boxes.xyxy.cpu().tolist(), result.keypoints.data.cpu().numpy()))
                continue
            result = one_result(net.track(frame,persist=True,tracker='bytetrack.yaml',
                               conf=min(c['confidence'],c['weapon']),**options))
            for box in result.boxes.cpu():
                label = net.names[int(box.cls.item())].lower().strip()
                conf = float(box.conf.item())
                x,y,r,b = map(int,box.xyxy[0].tolist())
                if label=='person':
                    masks.append((x,y,r,y+int((b-y)*.38) if b-y>r-x else b))
                if wanted and label not in wanted:
                    continue
                if conf < (c['weapon'] if label in Rules.weapons else c['confidence']):
                    continue
                key = f'{i}-{int(box.id.item())}' if box.id is not None else ''
                tracks.append(dict(id=key,name=label,confidence=conf,box=(x,y,r,b),model=name))
        enabled=bool(self.specialist and (not wanted or wanted.intersection({'gun','knife'})))
        sample=enabled and (not live or t>=self.next_scan)
        if sample:
            self.specialist.merge(frame,t,tracks,c,wanted)
            self.next_scan=t+c['scan_interval']
        latency = round((time.perf_counter()-start)*1000,1)
        gray = cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
        faces = self.face.detectMultiScale(gray,1.15,5,minSize=(24,24))
        for x,y,a,b in faces:
            masks.append((x-a//5,y-b//4,x+6*a//5,y+5*b//4))
        for _,kp in poses:
            pts = kp[:5][kp[:5,2]>.4,:2]
            if len(pts):
                x,y = map(int,pts.mean(0))
                radius = int(max(28, max(abs(pts[:,0]-x))*2))
                masks.append((x-radius,y-radius,x+radius,y+radius))
        protected = mask(frame,masks)
        events,paths,stats = self.rules.update(t,tracks,poses,w,h,specialist_sample=sample)
        stats.update(latency=latency,faces=len(faces),poses=len(poses),
                     specialist=enabled,specialist_sample=sample,strike_rule=bool(c['strikes'] and c['pose']))
        for event in events:
            event.update(models=self.models,detections=tracks,settings=c)
        annotated = draw(frame,tracks,dict(c,overlay=True,boxes=True,ids=True,labels=True))
        smooth=self.smoother.apply(tracks,t)
        same=all(display[k] for k in ('overlay','boxes','labels','ids')) and smooth==tracks
        raw=jpeg(annotated)
        safe=jpeg(draw(protected,tracks,dict(c,overlay=True,boxes=True,ids=True,labels=True)))
        if same:
            preview=safe if display['blur'] else raw
        else:
            preview=jpeg(draw(protected if display['blur'] else frame,smooth,display))
        return dict(preview=preview,
                    protected=safe,annotated=raw,events=events,paths=paths,stats=stats)


