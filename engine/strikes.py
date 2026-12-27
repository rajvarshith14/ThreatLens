"""Short pose sequences suggesting a strike. No inference about injury or intent."""
import math
from collections import deque


def match_people(people,poses):
    # A single pose cannot serve as both participants.
    pairs=[]
    for person in people:
        x,y,r,b=person['box']
        for i,((u,v,q,s),_) in enumerate(poses):
            area=max(0,min(r,q)-max(x,u))*max(0,min(b,s)-max(y,v))
            iou=area/max(1,(r-x)*(b-y)+(q-u)*(s-v)-area)
            if iou>.28:
                pairs.append((iou,person['id'],i))
    assigned={}
    used=set()
    for _,key,i in sorted(pairs,reverse=True):
        if key and key not in assigned and i not in used:
            assigned[key]=poses[i][1]
            used.add(i)
    return assigned


def point(kp,i):
    return tuple(map(float,kp[i,:2])) if kp[i,2]>=.4 else None


def midpoint(a,b):
    return ((a[0]+b[0])/2,(a[1]+b[1])/2)


def observe(kp):
    left,right=point(kp,5),point(kp,6)
    if not left or not right:
        return
    center=midpoint(left,right)
    hips=[p for i in (11,12) if (p:=point(kp,i))]
    scale=max(math.dist(left,right)*1.2,max((math.dist(center,p) for p in hips),default=0))
    if scale<18:
        return
    targets=[center,(center[0],center[1]+scale*.35)]
    if point(kp,0):
        targets.append(point(kp,0))
    arms={}
    for side in (0,1):
        shoulder,elbow,wrist=[point(kp,i+side) for i in (5,7,9)]
        if elbow and wrist:
            length=math.dist(shoulder,elbow)+math.dist(elbow,wrist)
            if .38*scale<length<2.6*scale:
                reach=math.dist(shoulder,wrist)
                arms[side]=(shoulder,wrist,reach,reach/length)
    return scale,targets,arms


class Strikes:
    def __init__(self):
        self.history=deque(maxlen=32)
        self.last={}
        self.candidates={}

    def update(self,t,people,poses,frame,c):
        now={key:obs for key,kp in match_people(people,poses).items() if (obs:=observe(kp))}
        while self.history and t-self.history[0][0]>.75:
            self.history.popleft()
        self.last={k:v for k,v in self.last.items() if t-v<c['cooldown']}
        events=[]
        for pair,(start,initial,event) in list(self.candidates.items()):
            if t-start>1.0:
                del self.candidates[pair]
            elif t-start>=.18 and all(k in now for k in pair):
                left,right=(now[k] for k in pair)
                distance=math.dist(left[1][0],right[1][0])
                del self.candidates[pair]
                # Reject continuing body convergence such as an embrace.
                if distance>=.78*initial and distance>=.55*(left[0]+right[0]):
                    event.update(frames=frame,confirmation_frames=event['confirmation_frames']+1,
                                 confirmation_seconds=round(event['confirmation_seconds']+t-start,3))
                    events.append(event)
                    self.last[pair]=t
        for actor,(scale,centers,arms) in now.items():
            for target,(other,targets,_) in now.items():
                pair=tuple(sorted((actor,target)))
                if actor==target or pair in self.last or pair in self.candidates or not .45<scale/other<2.2:
                    continue
                if any(actor in obs and target in obs and
                       math.dist(obs[actor][1][0],obs[target][1][0])<.5*(obs[actor][0]+obs[target][0])
                       for _,obs in self.history):
                    continue
                for side,(shoulder,wrist,reach,extension) in arms.items():
                    gap=min(math.dist(wrist,p) for p in targets)
                    if gap>other*.61 or extension<.82 or reach<scale*.75:
                        continue
                    for start,previous in self.history:
                        dt=t-start
                        if dt<.055 or actor not in previous or target not in previous:
                            continue
                        prior_scale,_,prior_arms=previous[actor]
                        if side not in prior_arms or not .65<prior_scale/scale<1.5:
                            continue
                        s0,w0,r0,_=prior_arms[side]
                        old_gap=min(math.dist(w0,p) for p in previous[target][1])
                        travel=math.hypot(wrist[0]-w0[0]-shoulder[0]+s0[0],
                                          wrist[1]-w0[1]-shoulder[1]+s0[1])/scale
                        if (reach/scale-r0/prior_scale<.13 or old_gap-gap<.32*other or
                                travel<.4 or travel/dt<c.get('strike_speed',1.65)):
                            continue
                        count=1+sum(actor in obs and target in obs and when>=start
                                    for when,obs in self.history)
                        self.candidates[pair]=(t,math.dist(centers[0],targets[0]),dict(category='Possible punch-like motion',severity='High',
                            track=f'{actor} / {target}',confidence=None,frames=frame,
                            model='YOLOv8 pose + temporal arm extension rule',
                            confirmation_frames=count,confirmation_seconds=round(dt,3),
                            reason=f'Rapid arm extension from track {actor} toward the upper body of track {target} over {dt:.2f}s. Contact, injury and intent are unverified.'))
                        break
                    if pair in self.candidates:
                        break
        self.history.append((t,now))
        return events
