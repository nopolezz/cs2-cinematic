"""Rank independent world-space camera moves against tracked players and optional nav data."""
from __future__ import annotations
import math
from bisect import bisect_right


def mix(a,b,k):
    return [x+(y-x)*k for x,y in zip(a,b)]


def move(p,yaw,d,h=0,side=0):
    r=math.radians(yaw)
    return [p[0]+math.cos(r)*d-math.sin(r)*side,p[1]+math.sin(r)*d+math.cos(r)*side,p[2]+h]


def bearing(a,b):
    return math.degrees(math.atan2(b[1]-a[1],b[0]-a[0]))


def angle(a,b):
    return (a-b+180)%360-180


def segment(keys,t):
    j=min(len(keys)-1,max(1,bisect_right(keys,t,key=lambda k:k["tick"])))
    a,b=keys[j-1:j+1]
    return a,b,max(0,min(1,(t-a["tick"])/(b["tick"]-a["tick"])))


def pose(keys,t):
    a,b,u=segment(keys,t)
    return (mix(a["xyz"],b["xyz"],u),mix(a["look_at"],b["look_at"],u),
            a["fov"]+(b["fov"]-a["fov"])*u)


def track(shot,who):
    rows=next((r["points"] for r in shot["tracks"] if r["id"]==who),[])
    return [p for p in rows if p["alive"]]


def sample(rows,t):
    if len(rows)==1:
        return rows[0]["xyz"],rows[0].get("duck",0)
    a,b,f=segment(rows,t)
    return mix(a["xyz"],b["xyz"],f),a.get("duck",0)*(1-f)+b.get("duck",0)*f


def key(t,eye,aim,fov,roll=0):
    return dict(tick=t,xyz=[round(x,3) for x in eye],look_at=[round(x,3) for x in aim],
                fov=round(fov,2),roll=round(roll,2))


def options(s,rows):
    kind=s["kind"]
    a,b=s["in_tick"],s["out_tick"]
    cam=s["camera"]
    fov=cam["fov_hint"]
    yield "原始建议", [key(p["tick"],p["xyz"],p["look_at"],fov) for p in cam["keys"]],0
    mid=(a+b)//2
    body=sample(rows,mid)[0]
    yaw=min(rows,key=lambda p:abs(p["tick"]-mid)).get("yaw") or 0
    path=bearing(rows[0]["xyz"],rows[-1]["xyz"]) if math.dist(rows[0]["xyz"],rows[-1]["xyz"])>45 else yaw
    focus=track(s,s.get("focus"))
    if focus and kind in ("opponent","shoulder"):
        yaw=bearing(body,sample(focus,mid)[0])
    ticks=sorted({a,b,mid,*range(a+16,b-6,16)})
    for sign in (1,-1):
        for variant in range(6):
            keys=[]
            for t in ticks:
                u=(t-a)/(b-a)
                ease=u*u*(3-2*u)
                pos,duck=sample(rows,t)
                lo,hi=(sample(rows,t+dt)[0] for dt in (-8,8))
                base=mix(pos,mix(lo,hi,.5),.48)
                aim=move(base,yaw,0,47-16*duck)
                lens=fov
                roll=0
                if kind=="identity" and variant<3:
                    # Approach from the front, easing the camera to a stop as the player passes.
                    name="侧前方迎拍"
                    axis=path+sign*(14+variant*15)
                    eye=move(base,axis,135-34*ease,48-14*duck,sign*(ease-.5)*17)
                    aim=move(base,path,3,46-14*duck,-sign*7)
                    lens=58-5*ease
                elif kind=="switch" and variant<3:
                    # Hold a stable axis over the draw, even through a rapid yaw change.
                    name="换枪侧面"
                    axis=yaw+sign*(47+variant*15)
                    eye=move(mix(body,base,.9),axis,108-19*ease,52-13*duck,sign*(ease-.5)*14)
                    aim=move(base,yaw,10,50-14*duck)
                    lens=50-5*math.sin(math.pi*u)
                elif kind in ("reverse","switch","approach"):
                    name={"reverse":"对手侧拍","switch":"持枪近景","approach":"绕行低机位"}[kind]
                    axis=(path if kind=="approach" else yaw)+sign*(46+variant*20)
                    distance={"reverse":139,"switch":102,"approach":158}[kind]-variant*8
                    anchor=mix(body,base,.69 if kind=="approach" else .77)
                    eye=move(anchor,axis,distance,32+10*ease if kind=="approach" else 51-11*duck,sign*(ease-.5)*32)
                    lens=(60 if kind=="approach" else 52)+variant*3-4*ease
                    if kind=="switch":
                        aim=move(aim,yaw,9,2)
                    if kind=="reverse":
                        # Shoot nearly along the path in a narrow tunnel, not through the side wall.
                        axis=path+sign*(4+variant*10)
                        eye=move(mix(body,base,.86),axis,125-variant*9,46+6*ease,sign*8*(ease-.5))
                        lens=53+variant*4
                elif kind=="runner":
                    # Let the runner move through the frame, not a rigid chase camera.
                    name="低位迎拍"
                    axis=yaw+sign*(8+variant*13)
                    eye=move(body,axis,197-variant*9,24+14*ease,sign*(ease-.5)*64)
                    aim=mix(move(body,yaw,0,43),aim,.36)
                    lens=41+5*ease
                    roll=sign*(1.3-2.3*ease)
                elif kind=="finish":
                    name="正侧面缓推"
                    axis=yaw+sign*(12+variant*15)
                    eye=move(base,axis,66-20*ease,47-16*duck+5*ease)
                    aim=move(base,yaw,6,60-16*duck)
                    lens=41-9*ease
                elif kind in ("flash_low","utility") and s.get("point"):
                    name="低机位同框"
                    point=s["point"]
                    axis=bearing(body,point)+sign*(4+variant*4)
                    eye=move(point,axis,145+variant*14,16+7*ease,sign*(ease-.5)*14)
                    near=move(point,0,0,3)
                    # Blend sight directions, keeping both near and far action in frame.
                    guide=mix(eye,aim,math.dist(eye,near)/max(1,math.dist(eye,aim)))
                    aim=mix(near,guide,.44+.32*ease)
                    lens=61-5*ease
                elif kind in ("shoulder","opponent"):
                    name="越肩推进"
                    axis=yaw+sign*variant*6
                    eye=move(base,axis,-97+24*ease,63-16*duck,sign*(27+variant*3))
                    dst=move(sample(focus,t)[0],0,0,46) if focus else move(aim,yaw,140)
                    aim=mix(aim,dst,.38+.38*ease)
                    lens=60-5*ease
                elif kind in ("blinded","objective"):
                    name="反应近景" if kind=="blinded" else "动作近景"
                    axis=yaw+sign*(18+variant*24)
                    eye=move(base,axis,117-24*ease,54-15*duck,sign*14*(1-ease))
                    aim=move(base,yaw,6,(57 if kind=="blinded" else 34)-15*duck)
                    lens=fov+8-6*ease
                else:
                    name={"ally_fall":"侧后方横移","rotate":"转点斜跟","clutch":"低位侧移","identity":"侧面滑轨"}.get(kind,"侧移")
                    axis=(yaw if kind=="ally_fall" else path)+sign*(92+variant*15)
                    dist=157-variant*14
                    anchor=mix(body,base,.12) if kind=="ally_fall" else base
                    eye=move(anchor,axis,dist,cam["height_hint"],sign*(ease-.5)*60)
                    lens=max(46,fov)+4*variant
                keys.append(key(t,eye,aim,lens,roll))
            yield name+(" · 左" if sign>0 else " · 右")+" %d"%(variant+1),keys,variant


def margin(eye,aim,point,fov):
    def pitch(pt):
        return math.degrees(math.atan2(pt[2]-eye[2],math.dist(pt[:2],eye[:2])))
    horizontal=abs(angle(bearing(eye,aim),bearing(eye,point)))/(fov/2)
    vertical=abs(pitch(point)-pitch(aim))/math.degrees(math.atan(math.tan(math.radians(fov/2))*.56))
    return max(horizontal,vertical)


def grade(s,keys,rows,floor):
    a,b=s["in_tick"],s["out_tick"]
    size=max(12,min(96,math.ceil((b-a)/5)))
    unsupported=gaps=framing=near=0
    dirs=[]
    targets=[]
    for i in range(size+1):
        t=a+(b-a)*i/size
        eye,aim,fov=pose(keys,t)
        pos,duck=sample(rows,t)
        h={"finish":60,"blinded":57,"objective":34}.get(s["kind"],46)
        target=move(pos,rows[-1].get("yaw") or 0,6 if s["kind"]=="finish" else 0,h-16*duck)
        targets.append([round(x,2) for x in target])
        near+=math.dist(eye,target)<25
        dirs.append(bearing(eye,aim))
        test=[target]
        if s["kind"]=="flash_low" and s.get("point"):
            test.append(s["point"])
        framing+=max(margin(eye,aim,p,fov) for p in test)>.88
        if floor:
            unsupported+=not floor.support(eye)
            # A missing floor is a warning, not proof of occlusion.
            n=max(4,min(48,math.ceil(math.dist(eye,target)/22)))
            gaps+=sum(not floor.support(mix(eye,target,j/n)) for j in range(1,n))/(n-1)
    speed=max(abs(angle(y,x)) for x,y in zip(dirs,dirs[1:]))*size*64/(b-a)
    rates=[v/(size+1) for v in (unsupported,gaps,framing,near)]
    penalty=sum(x*w for x,w in zip(rates,(58,45,75,120)))+min(35,max(0,speed-100)*.12)
    return dict(cost=round(penalty,2),unsupported=round(rates[0],3) if floor else None,
                gaps=round(rates[1],3) if floor else None,off_center=round(rates[2],3),
                close=round(rates[3],3),pan=round(speed,1)),targets


def rank(shot,floor,custom=None):
    rows=track(shot,shot["target"])
    if not rows:
        raise ValueError("缺少人物轨迹，无法选择机位。")
    choices=[]
    for name,keys,variant in options(shot,rows):
        if len(keys)<2:
            continue
        metrics,targets=grade(shot,keys,rows,floor)
        score=metrics["cost"]+variant*.6+(4 if name=="原始建议" else 0)
        if shot["kind"] in ("identity","switch") and not name.startswith(("侧前方迎拍","换枪侧面")):
            score+=9
        if shot["kind"]=="switch" and " · 左" in name:
            score+=3
        choices.append(dict(name=name,keys=keys,score=round(score,2),metrics=metrics,targets=targets))
    choices.sort(key=lambda c:c["score"])
    if custom is not None:
        metrics,targets=grade(shot,custom,rows,floor)
        choices.insert(0,dict(name="指定机位",keys=custom,score=metrics["cost"],metrics=metrics,targets=targets))
    best=choices[0]
    m=best["metrics"]
    warnings=[]
    if not floor:
        warnings.append("无导航数据")
    if (m["unsupported"] or 0)>.1:
        warnings.append("机位可能越界")
    if (m["gaps"] or 0)>.12:
        warnings.append("视线可能受阻")
    if m["off_center"]>.1 or m["close"]:
        warnings.append("构图需复核")
    if m["pan"]>150:
        warnings.append("横摇偏快")
    return dict(options=len(choices),warnings=warnings,selected=best,
                original=next((c["metrics"] for c in choices if c["name"]=="原始建议"),None),
                backups=[{k:v for k,v in c.items() if k!="targets"} for c in choices[1:3]])
