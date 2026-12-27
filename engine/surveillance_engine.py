"""Local model inference, tracking, redaction and display."""
import time
import cv2
from . import ROOT,LITE
from .rules import Rules
from .weapons import Weapons, NAME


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
            roi[:] = cv2.GaussianBlur(cv2.resize(small,roi.shape[1::-1]),(17,17),0)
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
        if LITE:
            from .lite import LiteDetector
            self.lite = LiteDetector(config)
            self.classes = self.lite.classes
            self.models = {name:'YOLOv8 ONNX 320, opset 12' for name in self.classes}
            self.reset()
            return
        import torch
        from ultralytics import YOLO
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
        if self.specialist:
            self.specialist.reset()
            self.classes[NAME]=['gun','knife']
            self.models[NAME]='tinylens/weapon-detector-small fdc931a INT8'
        if LITE:
            self.lite.reset()
        for net in self.networks.values():
            for tracker in getattr(net.predictor, 'trackers', []):
                tracker.reset()

    def process_frame(self, frame, t, display):
        c = self.config
        options = dict(imgsz=c['size'],device=c['device'],verbose=False)
        start = time.perf_counter()
        h,w = frame.shape[:2]
        tracks, masks, poses = [], [], []
        wanted = {k.strip().lower() for k in c['classes'].split(',') if k.strip()}
        if LITE:
            tracks,masks,poses = self.lite.predict(frame,t,c,wanted,Rules.weapons)
        for i,(name,net) in enumerate(self.networks.items()):
            if net.task=='pose':
                if any(o['name']=='person' for o in tracks):
                    result = net(frame,**options)[0]
                    if result.keypoints is not None:
                        poses = list(zip(result.boxes.xyxy.cpu().tolist(), result.keypoints.data.cpu().numpy()))
                continue
            result = net.track(frame,persist=True,tracker='bytetrack.yaml',
                               conf=min(c['confidence'],c['weapon']),**options)[0]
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
        if self.specialist and (not wanted or wanted.intersection({'gun','knife'})):
            self.specialist.merge(frame,t,tracks,c,wanted)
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
        events,paths,stats = self.rules.update(t,tracks,poses,w,h)
        stats.update(latency=latency,faces=len(faces),poses=len(poses),
                     specialist=bool(self.specialist),strike_rule=bool(c['strikes'] and c['pose']))
        for event in events:
            event.update(models=self.models,detections=tracks,settings=c)
        annotated = draw(frame,tracks,dict(c,overlay=True,boxes=True,ids=True,labels=True))
        preview = jpeg(draw(protected if display['blur'] else frame,tracks,display))
        use_preview = all(display[k] for k in ('blur','overlay','boxes','labels','ids'))
        return dict(preview=preview,
                    protected=preview if use_preview else jpeg(draw(protected,tracks,dict(c,overlay=True,boxes=True,ids=True,labels=True))),
                    annotated=jpeg(annotated),events=events,paths=paths,stats=stats)


