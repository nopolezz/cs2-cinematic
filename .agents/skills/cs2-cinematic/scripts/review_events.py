"""Group observations on the unretimed source clock. No mutation or recapture."""
from collections import Counter
from math import hypot

LEVELS=("priority","review","uncertain","context")
RANK={k:i for i,k in enumerate(LEVELS)}


def overlap(a,b):
    x,y,u,v=a
    l,t,r,d=b
    both=max(0,min(u,r)-max(x,l))*max(0,min(v,d)-max(y,t))
    return both/max(1,(u-x)*(v-y)+(r-l)*(d-t)-both)


def centre(box):
    x,y,u,v=box
    return (x+u)/2,(y+v)/2


def affinity(track,n,z):
    last,prev=track[-1]
    a,b=prev["box"],z["box"]
    x,y=centre(a)
    if len(track)>1:
        m,before=track[-2]
        l,t=centre(before["box"])
        k=min(2.,(n-last)/(last-m))
        x+=(x-l)*k
        y+=(y-t)*k
    u,v=centre(b)
    distance=hypot(x-u,y-v)
    scale=min(prev["area"],z["area"])/max(prev["area"],z["area"])
    iou=overlap(a,b)
    if scale<.18 or (iou<.10 and distance>26):
        return 0
    return .5*iou+.3*scale+.2*max(0,1-distance/40)


def tracks(rows,fps):
    active=[]
    for row in rows:
        n=row["raw"]
        for t in active[:]:
            if n-t[-1][0]>round(fps*.042):
                yield t
                active.remove(t)
        zs=row.get("regions",[])
        if not zs:
            continue
        # One observation per chain per frame. No merge across independent objects.
        choices=sorted(((affinity(t,n,z),i,j) for i,t in enumerate(active)
                        for j,z in enumerate(zs)),reverse=True)
        taken=set()
        used=set()
        for score,i,j in choices:
            if score>.16 and i not in taken and j not in used:
                active[i].append((n,zs[j]))
                taken.add(i)
                used.add(j)
        for j,z in enumerate(zs):
            if j not in used:
                active.append([(n,z)])
    yield from active


def event(kind,start,last,level,reason,**extra):
    return dict(kind=kind,start=start,last=last,level=level,reasons=[reason],**extra)


def shape(z):
    x,y,u,v=z["box"]
    fill=len(z["cells"])*225/max(1,(u-x)*(v-y))
    loss=z.get("loss") or 0.
    luma,chroma,edges,texture=z["residual"]
    hard=(z.get("dark",0)>.74 and fill>.65 and luma>30)
    abrupt=(z["area"]>=.06 and fill>.60 and loss>.75 and z["points"]>=8
            and (edges>=10 or texture>=4) and luma>=24)
    return hard,abrupt


def sweep(track,points):
    # A cropped foreground can fluctuate in height while crossing horizontally.
    # Require sustained motion along the dominant axis, not a single jump.
    if len(points)<6:
        return False
    axis=max((0,1),key=lambda j:abs(points[-1][j]-points[0][j]))
    x=[p[axis] for p in points]
    distance=x[-1]-x[0]
    if abs(distance)<54:
        return False
    t0=track[0][0]
    rate=distance/(track[-1][0]-t0)
    errors=sorted(abs(y-x[0]-(n-t0)*rate) for y,(n,_) in zip(x,track))
    return (errors[int(.8*len(x))]<max(18,.16*abs(distance))
            and max(abs(a-b) for a,b in zip(x,x[1:]))<.45*abs(distance))


def local_event(c,track,moving):
    first,end=track[0][0],track[-1][0]
    def importance(pair):
        z=pair[1]
        hard,abrupt=shape(z)
        return hard,abrupt,z["area"]
    raw,z=max(track,key=importance)
    hard,abrupt=shape(z)
    x,y,u,v=z["box"]
    area=z["area"]
    points=[centre(a["box"]) for _,a in track]
    distance=hypot(points[-1][0]-points[0][0],points[-1][1]-points[0][1])
    travel=sum(hypot(a-d,b-e) for (a,b),(d,e) in zip(points,points[1:]))
    consistent=(len(track)>=4 and distance>28 and distance>=.76*travel
                and max(hypot(a-d,b-e) for (a,b),(d,e) in zip(points,points[1:]))<.55*distance) or sweep(track,points)
    peak_actor=z.get("actor")
    actor=peak_actor is not None and peak_actor>.30
    pov=c["kind"]=="pov"
    hud=pov and x>=330 and v<=60 and area<=.04
    weapon=pov and v>=240 and u>=240 and y>=105 and area<=.18
    bright_pulse=any(a.get("light_delta",0)>40 and b.get("light_delta",0)<-40
                     and v-u<=c["fps"]*.025 and overlap(a["box"],b["box"])>.65
                     and max(a["area"],b["area"])<.04 for (u,a),(v,b) in zip(track,track[1:]))
    light=bright_pulse or any(q["residual"][2]<10 and q["area"]<.25
              and abs(q.get("warm_delta",0))>.10 and abs(q.get("light_delta",0))>=12
              and q["warm_delta"]*q["light_delta"]>0 for _,q in track)
    large=area>=.30
    pair=next(iter(moving.get(raw,{}).get("pairs",[])),{})
    # Regional model outliers are not necessarily failed LK tracks.
    # Use the wider retention only as counterevidence, never as a veto.
    parallax=(area<.14 and pair.get("retention",0)>=.90 and
              hypot(pair.get("dx",0),pair.get("dy",0))>=2.5 and
              pair.get("model") in ("affine","projective"))
    moving_edge=area<.14 and z["border"] and len(track)>=6 and travel>50
    # A likely actor, gun or HUD never suppresses a blackout or a large tear.
    if hard:
        level,reason="priority","black_patch"
    elif abrupt and not consistent and (parallax or moving_edge):
        level,reason="review","parallax" if parallax else "moving_edge"
    elif large or (abrupt and (not consistent or area>=.22)):
        level,reason="priority","local_jump"
    elif consistent:
        level,reason="context","sweep"
    elif hud:
        level,reason="context","hud"
    elif light and (z["residual"][2]<10 or area<.045):
        level,reason="context","flash"
    elif weapon:
        level,reason="context","weapon"
    elif actor and area<.16:
        level,reason="context","actor"
    elif area>=.12 or (area>=.045 and (z["loss"] or 0)>.65 and z["points"]>=10):
        level,reason="review","local_change"
    else:
        level,reason="context","minor"
    e=event("local",first,end,level,reason,peak=raw,area=area,box=z["box"],samples=len(track),
            retention=pair.get("retention"),
            displacement=round(distance,1),travel=round(travel,1),
            raw_frames=[n for n,_ in track],loss=z["loss"],actor=peak_actor)
    for test,label in ((actor,"actor"),(light and level=="context","flash"),(weapon,"weapon"),(hud,"hud"),(consistent,"sweep")):
        if test and label not in e["reasons"]:
            e["reasons"].append(label)
    return e


def runs(points,gap):
    group=[]
    for n in sorted(set(points)):
        if group and n-group[-1]>gap:
            yield group
            group=[]
        group.append(n)
    if group:
        yield group


def analyze(c):
    rows=c["local"]["rows"]
    moving={r["raw"]:r for r in c["motion"]["rows"]}
    events=[local_event(c,t,moving) for t in tracks(rows,c["fps"])]
    if sum(e["samples"] for e in events)!=sum(len(row.get("regions",[])) for row in rows):
        raise ValueError("局部变化存在遗漏。")
    lights={r["raw"] for r in rows if r.get("exposure")}
    evidence={}
    def add(code,n):
        evidence.setdefault(code,[]).append(n)
    for r in c["motion"]["rows"]:
        n=r["raw"]
        if r["state"] in ("break","unknown"):
            add("exposure" if n in lights else r["state"],n)
    for row in rows:
        if row["state"]=="unknown":
            add("exposure" if row.get("exposure") else "unknown",row["raw"])
    levels=dict(black="priority",white="review",uniform="review",collapse="review",
                patch="review",exposure="context",unknown="uncertain",jump="review",
                texture_loss="review",feature_loss="review",expansion="review",repeated_texture="review")
    levels["break"]="priority"
    for w in c["d1"].get("edge_black",[]):
        events.append(dict(kind="motion",level="review",reasons=["edge_black"],**w))
    for r in c["d1"]["flags"]:
        for code in r["codes"]:
            if code!="jump" or r["raw"] not in lights:
                add(code,r["raw"])
    for r in c["d2"]["samples"]:
        for code in r["signals"]:
            add(code,r["raw"])
    for code,nums in evidence.items():
        for group in runs(nums,max(1,c["fps"]//60)):
            start,last=group[0],group[-1]
            reason,level=code,levels.get(code,"review")
            if code=="jump" and all(any(p.get("model") and p["gap"]==1 and hypot(p["dx"],p["dy"])>=2
                                        for p in moving.get(n,{}).get("pairs",[]))
                                    and any(p.get("drift_px",99)<2 for p in moving.get(n,{}).get("pairs",[]))
                                    for n in group):
                reason,level="turn","context"
            events.append(event("motion",start,last,level,reason,samples=len(group)))
    return events


def finalize(c,events):
    # Only simultaneous, independent geometry / occlusion evidence raises risk.
    for e in events:
        if e["kind"]!="local":
            continue
        linked=[x for x in events if x["kind"] in ("geometry","occlusion") and
                max(e["start"],x["start"])<=min(e["last"],x["last"]) and
                x["level"] in ("review","priority")]
        if linked:
            e["reasons"].append("corroborated")
            e["level"]="priority" if e["level"]=="priority" or any(
                x["level"]=="priority" or "environment_candidate" in x["reasons"] for x in linked) else "review"
    events.sort(key=lambda e:(RANK[e["level"]],e["start"],e["last"]))
    return dict(index=c["index"],shot=c["shot"],source=c["source"],fps=c["fps"],
                first=c["first"],count=c["count"],mask=c["mask_mode"],
                counts=dict(Counter(e["level"] for e in events)),events=events)
