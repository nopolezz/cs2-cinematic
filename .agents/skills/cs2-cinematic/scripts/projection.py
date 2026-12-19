"""02-B1: offline pinhole estimates, source ownership and exposure clocks."""
from bisect import bisect_right
from collections import Counter
import math

import director as d
from cutlist import RATE, FPS, require

WIDTH, HEIGHT = 1920, 1080
# Empirical convention for this project's HLAE 16:9 captures. Not a camera calibration.
FOV_ASPECT = 4/3
NEAR = .01


def axes(eye, aim, roll):
    require(math.dist(eye, aim)>NEAR, "机位与注视点重合。")
    yaw=math.atan2(aim[1]-eye[1],aim[0]-eye[0])
    pitch=math.atan2(aim[2]-eye[2],math.dist(aim[:2],eye[:2]))
    y,p,r=yaw,pitch,math.radians(roll)
    cy,sy,cp,sp,cr,sr=math.cos(y),math.sin(y),math.cos(p),math.sin(p),math.cos(r),math.sin(r)
    forward=(cp*cy,cp*sy,sp)
    right=(sy*cr+sp*cy*sr,-cy*cr+sp*sy*sr,-cp*sr)
    up=(sy*sr-sp*cy*cr,-cy*sr-sp*sy*cr,cp*cr)
    return right,up,forward


class Camera:
    def __init__(self,eye,aim,fov,roll=0,base=FOV_ASPECT):
        require(len(eye)==len(aim)==3 and 0<fov<180 and base>0
                and all(math.isfinite(v) for v in (*eye,*aim,fov,roll,base)), "机位坐标或镜头角度无效。")
        self.eye=eye
        self.axes=axes(eye,aim,roll)
        self.focal=HEIGHT*base/(2*math.tan(math.radians(fov/2)))

    def pixel(self,xyz):
        x,y,z=(a-b for a,b in zip(xyz,self.eye))
        side,up,depth=(a*x+b*y+c*z for a,b,c in self.axes)
        if depth<=NEAR:
            return None
        return [round(WIDTH/2+self.focal*side/depth,2),round(HEIGHT/2-self.focal*up/depth,2)]


def at_tick(keys,tick,base=FOV_ASPECT):
    # record.js interpolates eye and target before deriving orientation.
    a,b,u=d.segment(keys,tick)
    return Camera(*d.pose(keys,tick),a["roll"]+(b["roll"]-a["roll"])*u,base)


def sample(rows,tick,max_gap=12):
    if not rows or tick<rows[0]["tick"] or tick>rows[-1]["tick"]:
        return None,"outside_track"
    i=bisect_right(rows,tick,key=lambda p:p["tick"])-1
    a=rows[i]
    if not a["alive"]:
        return None,"not_alive"
    b=a if a["tick"]==tick else rows[i+1]
    if not b["alive"]:
        return None,"death_transition"
    gap=b["tick"]-a["tick"]
    if gap>max_gap:
        return None,"track_gap"
    f=(tick-a["tick"])/gap if gap else 0.
    yaw=None
    if a.get("yaw") is not None and b.get("yaw") is not None:
        yaw=a["yaw"]+d.angle(b["yaw"],a["yaw"])*f
    duck=a.get("duck",0)*(1-f)+b.get("duck",0)*f
    return (d.mix(a["xyz"],b["xyz"],f),yaw,min(1,max(0,duck))),None


def body(cam,rows,tick,max_gap=12):
    state,reason=sample(rows,tick,max_gap)
    if reason:
        return dict(state=reason)
    pos,yaw,duck=state
    # Approximate feet-relative body volumes in game units. Excludes weapons.
    def pt(a,h,side=0):
        return cam.pixel(d.move(pos,yaw or 0,a if yaw is not None else 0,h,side))
    head=63-17*duck
    shoulder=51-15*duck
    hip=33-13*duck
    marks=dict(head=pt(5,head),chest=pt(2,shoulder-5),hip=pt(0,hip),feet=pt(0,0))
    if yaw is not None:
        marks.update(left=pt(2,shoulder,9),right=pt(2,shoulder,-9),
                     knee_l=pt(3+5*duck,16,5),knee_r=pt(3+5*duck,16,-5),
                     foot_l=pt(0,2,6),foot_r=pt(0,2,-6))
    hull=[]
    for h,advance,depth,width in [(0,0,10,10),(hip,0,9,10),(shoulder,2,10,13),(head+8,5,7,7)]:
        for side in (-1,1):
            for front in (-1,1):
                if yaw is None:
                    p=d.move(pos,0,front*13,h,side*13)
                    hull.append(cam.pixel(p))
                else:
                    hull.append(pt(advance+front*depth,h,side*width))
    if any(p is None for p in hull):
        return dict(state="near_plane" if any(p is not None for p in hull) else "behind",marks=marks)
    xs,ys=zip(*hull)
    box=[min(xs),min(ys),max(xs),max(ys)]
    x0,y0,x1,y1=box
    clipped=[max(0,x0),max(0,y0),min(WIDTH,x1),min(HEIGHT,y1)]
    if clipped[2]<=clipped[0] or clipped[3]<=clipped[1]:
        clipped=None
    return dict(state="offscreen" if not clipped else "inside" if box==clipped else "partial",
                box=box,clipped=clipped,marks=marks,duck=round(duck,3))


def tracks(shot):
    selected={k:shot.get(k) for k in ("target","focus") if shot.get(k)}
    return {key:next((x["points"] for x in shot["tracks"] if x["id"]==who),[])
            for key,who in selected.items()}


def project(shot,actors,keys,tick):
    cam=at_tick(keys,tick)
    gap=max(12,2*math.ceil((shot["out_tick"]-shot["in_tick"])/180))
    result={k:body(cam,rows,tick,gap) for k,rows in actors.items()}
    if shot.get("point") is not None:
        # Fixed world reference, never a tracked grenade.
        result["event_point"]=cam.pixel(shot["point"])
    if not keys[0]["tick"]<=tick<=keys[-1]["tick"]:
        result["camera_held"]=True
    return result


def frame_for_tick(clip,tick):
    # Same half-open editing convention as sequence.reflow, not the shutter window.
    pos=(tick-clip["lo"])*clip["fps"]/RATE
    if not 0<=pos<clip["count"] or not clip["lo"]<=tick<clip["hi"]:
        return None
    return clip["a"]+bisect_right(clip["edges"],pos)-1


def frames_for_tick(clips,tick):
    return [(i,n) for i,c in enumerate(clips,1) if (n:=frame_for_tick(c,tick)) is not None]


def frame_for_source(clip,source):
    """Owner of a source frame's centre, not necessarily its only exposure."""
    pos=source-clip["first"]
    if not 0<=pos<clip["count"]:
        return None
    return clip["a"]+bisect_right(clip["edges"],pos+.5)-1


def clock(c,n):
    require(0<=n<c["n"],"帧号超出入剪区间。")
    a,b=c["edges"][n:n+2]
    lo,hi=c["first"]+a,c["first"]+b
    # Match Sample.cs decimal precision, centered exposure and integer sample indices.
    x,y=float(f"{a:.10f}"),float(f"{b:.10f}")
    pad=(360-c.get("post",{}).get("shutter",270))/720
    left,right=x+pad*(y-x),y-pad*(y-x)
    first,last=math.floor(left),math.ceil(right)-1
    if round(256*(min(first+1,right)-left)/(right-left))==0:
        first+=1
    if round(256*(last-left)/(right-left))==256:
        last-=1
    first,last=first+c["first"],last+c["first"]
    source=math.floor((lo+hi)*.5)
    require(c["first"]<=first<=source<=last<c["first"]+c["count"],"快门范围超出原片。")
    return dict(frame=c["a"]+n,interval=[lo,hi],exposure=[first,last],raw=source,
                center_tick=c["origin"]+(lo+hi)*.5*RATE/c["fps"],
                tick=c["origin"]+source*RATE/c["fps"])


def exposures_for_source(c,source):
    """A source frame may contribute to two neighbouring exposures or to neither."""
    owner=frame_for_source(c,source)
    if owner is None:
        return []
    result=[]
    for frame in range(max(c["a"],owner-1),min(c["b"],owner+2)):
        first,last=clock(c,frame-c["a"])["exposure"]
        if first<=source<=last:
            result.append(frame)
    return result


def check_clock(c,cursor):
    require(c["a"]==cursor and c["b"]==cursor+c["n"] and c["n"]>0 and c["fps"] in (240,480)
            and c["first"]>=0 and len(c["edges"])==c["n"]+1 and c["edges"][0]==0
            and c["edges"][-1]==c["count"] and all(.99999<=b-a<14 for a,b in zip(c["edges"],c["edges"][1:]))
            and 180<=c.get("post",{}).get("shutter",270)<=360,
            c["shot"]+" 时间线不连续或采样边界无效。")
    for name,frame in (("lo",c["first"]),("hi",c["first"]+c["count"])):
        require(abs(c[name]-(c["origin"]+frame*RATE/c["fps"]))<1e-6,c["shot"]+" 原片时钟不符。")
    for key,local in c["moments"].items():
        require(frame_for_tick(c,int(key))==cursor+local,c["shot"]+" 事件落帧不符。")


def preview(shot,keys):
    actors=tracks(shot)
    states=Counter()
    points=[]
    for t in range(shot["in_tick"],shot["out_tick"]+1):
        result=project(shot,actors,keys,t)
        states[result["target"]["state"]]+=1
        if t in (shot["in_tick"],shot["event_tick"],shot["out_tick"]):
            points.append(dict(tick=t,**result))
    return dict(shot=shot["id"],range=[shot["in_tick"],shot["out_tick"]],states=dict(states),samples=points)
