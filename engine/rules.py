"""Rules use source seconds and normalized image coordinates."""
import math
from collections import deque
from .strikes import Strikes


def torso(box, poses):
    x,y,r,b = box
    best = .3
    match = None
    for (a,d,e,f), kp in poses:
        area = max(0,min(r,e)-max(x,a))*max(0,min(b,f)-max(y,d))
        score = area/max(1,(r-x)*(b-y)+(e-a)*(f-d)-area)
        if score>best:
            best,match = score,kp
    if match is not None and min(match[[5,6,11,12],2])>.4:
        sx,sy = match[5:7,:2].mean(0)
        hx,hy = match[11:13,:2].mean(0)
        return abs(sx-hx)>1.25*abs(sy-hy),float(sy)


class Rules:
    weapons = {'knife','gun','firearm','pistol','handgun','rifle','shotgun','weapon','blade'}

    def __init__(self,c):
        self.c = c
        self.memory = {}
        self.pending = {}
        self.sent = {}
        self.counts = deque()
        self.frame = 0
        self.strikes = Strikes()

    def update(self,t,tracks,poses,w,h,*,specialist_sample=True):
        c = self.c
        self.frame += 1
        events,paths = [],[]
        active = {}
        # Skipping a model is neither a negative nor a confirming observation.
        if not specialist_sample:
            active.update({k:v for k,v in self.pending.items() if str(k[1]).startswith('W')})
        people = [o for o in tracks if o['name']=='person']
        n = len(people)
        if c.get('pose') and c.get('strikes',True):
            events.extend(self.strikes.update(t,people,poses,self.frame,c))
        density = sum((r-x)*(b-y) for x,y,r,b in (o['box'] for o in people))/(w*h)

        def signal(category,severity,reason,obj=None,delay=None):
            key = (category,obj['id'] if obj else '')
            since,num = self.pending.get(key,(t,0))
            active[key] = since,num+1
            if num<1 or t-since+1e-6 < (c['hold'] if delay is None else delay):
                return False
            last = self.sent.get(key,-math.inf)
            self.sent[key] = t
            if t-last >= c['cooldown']:
                events.append(dict(category=category,severity=severity,reason=reason,
                                   track=key[1],confidence=obj['confidence'] if obj else None,
                                   model=obj['model'] if obj else 'yolov8n.pt',frames=self.frame,
                                   confirmation_frames=num+1,confirmation_seconds=round(t-since,3)))
            return True

        if n>=c['crowd']:
            signal('Crowd threshold','Medium',f"{n} people, threshold {c['crowd']}")
        self.counts.append((t,n))
        while self.counts[0][0]<t-5:
            self.counts.popleft()
        delta = n-self.counts[0][1]
        if abs(delta)>=max(2,c['crowd']//2) and max(n,n-delta)>=c['crowd']:
            signal('Rapid gathering' if delta>0 else 'Sudden dispersal','Medium',
                   f'Visible count changed by {delta:+} within five seconds')

        self.memory = {k:v for k,v in self.memory.items() if t-v['seen']<2}
        for o in tracks:
            key,name = o['id'],o['name']
            if not key:
                continue
            x,y,r,b = o['box']
            p = ((x+r)/2/w,b/h)
            m = self.memory.setdefault(key,dict(anchor=p,at=t,seen=t,entries=[],inside=False))
            m['seen'] = t
            distance = math.dist(p,m['anchor'])
            speed = distance/max(.01,t-m['at'])
            if distance>.018 and t-m['at']>=.15:
                paths.append([key,*m['anchor'],*p])
                m.update(anchor=p,at=t)
            if name in self.weapons:
                category = ('Possible knife visible' if name=='knife' else
                            'Possible weapon visible' if name in ('weapon','blade') else
                            'Possible firearm visible')
                overlap = [a['id'] for a in people if a['box'][0]<(x+r)/2<a['box'][2]
                           and a['box'][1]<(y+b)/2<a['box'][3]]
                signal(category,'Critical',f'{name} detected across frames. A photo or screen may trigger this alert. Overlapping person tracks {overlap}. Possession unverified.',o,c.get('weapon_hold',.25) if o['model']=='tinylens.onnx' else None)
            if name in ('backpack','suitcase','handbag'):
                nearby = any(math.dist(p,((a['box'][0]+a['box'][2])/2/w,a['box'][3]/h))<.22 for a in people)
                if nearby or math.dist(p,m.get('fixed',p))>.03:
                    m.pop('fixed',None)
                else:
                    m.setdefault('fixed',p)
                    signal('Possibly unattended object','High',f"{name} stationary without a nearby visible person for {c['unattended']}s",o,c['unattended'])
            if name!='person':
                continue
            inside = c['zone'] and c['left']<=p[0]*100<=c['right'] and c['top']<=p[1]*100<=c['bottom']
            if inside:
                entered = m.setdefault('entered',t)
                reason = f'Zone A, first seen at {entered:.2f}s, present {t-entered:.1f}s'
                if signal('Restricted area presence','Critical',reason,o) and not m['inside']:
                    m['inside'] = True
                    m['entries'].append(t)
                signal('Loitering','Medium',reason,o,c['dwell'])
                if speed>c['speed']:
                    signal('Fast movement in zone','Medium',f'Zone A, {speed:.2f} normalized image units/s',o,.3)
                m['entries'] = [a for a in m['entries'] if t-a<=60]
                if len(m['entries'])>=3:
                    signal('Repeated zone entry','Medium','Zone A entered three times in one minute',o)
            elif m['inside']:
                if signal('Restricted area exit','Informational','Track moved outside Zone A',o,.2):
                    m['inside'] = False
                    m.pop('entered',None)
            else:
                m.pop('entered',None)
            pose = torso(o['box'],poses)
            if pose:
                horizontal,sy = pose
                if not horizontal and b-y>r-x:
                    m['upright'] = (t,sy,b-y)
                    m.pop('drop',None)
                if horizontal and r-x>b-y:
                    prior,shoulder,height = m.get('upright',(-100,0,h))
                    if t-prior<=2 and sy-shoulder>.28*height:
                        m['drop'] = True
                    if m.get('drop'):
                        signal('Possible fall','High','Shoulders dropped after upright pose and torso became horizontal',o,.5)
                    signal('Sustained horizontal posture','High','Horizontal torso and wide person box for five seconds',o,5)
        self.pending = active
        self.sent = {k:v for k,v in self.sent.items() if t-v<c['cooldown']}
        return events,paths,dict(people=n,objects=len(tracks)-n,density=round(density,4),
                                  pending=sum(k not in self.sent for k in active))
