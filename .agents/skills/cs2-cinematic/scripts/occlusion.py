"""Multi-region image evidence on measured source frames. No depth or identity inference."""
from collections import Counter
import numpy as np
import cv2 as cv

from tracking import SUPPORTED, SIZE

ZONES = ("head", "shoulders", "chest", "torso", "legs")
BODY = ("shoulders", "chest", "torso")


def bounds(point, rx, ry):
    x, y = point
    a, b, c, d = round(x-rx), round(y-ry), round(x+rx), round(y+ry)
    box = [max(0,a), max(0,b), min(c,SIZE[0]), min(d,SIZE[1])]
    w, h = box[2]-box[0], box[3]-box[1]
    if w<=0 or h<=0:
        return dict(state="outside")
    fraction = w*h/max(1,(c-a)*(d-b))
    state = "cropped" if fraction < .55 else "tiny" if min(w,h)<12 else "sample"
    return dict(state=state, box=box, in_frame=round(fraction,3))


def regions(pose, row):
    target = pose["target"]
    marks = target.get("marks",{})
    zones = {k:dict(state="unavailable") for k in ZONES}
    if target["state"] in ("inside","partial") and marks.get("head") and marks.get("chest"):
        head, chest = (np.asarray(marks[k],float) for k in ("head","chest"))
        r = float(np.linalg.norm(head-chest))*.33
        if 2 <= r <= 480:
            # Fixed projected probe so loss of a visual anchor cannot itself cause an appearance jump.
            zones["head"] = bounds(head, r, 1.15*r)
            zones["chest"] = bounds(chest, 1.05*r, .61*r)
            if marks.get("left") and marks.get("right"):
                a,b = np.array(marks["left"]), np.array(marks["right"])
                zones["shoulders"] = bounds((a+b)/2, max(r,abs(a[0]-b[0])/2+.25*r), .47*r)
            if marks.get("hip"):
                hip = np.array(marks["hip"])
                zones["torso"] = bounds((chest+hip)/2, .95*r, .68*r)
            if marks.get("knee_l") and marks.get("knee_r"):
                knees = (np.array(marks["knee_l"])+marks["knee_r"])/2
                zones["legs"] = bounds(knees, 1.05*r, 1.15*r)
            if row["state"] in SUPPORTED:
                zones["tracked_head"] = bounds(row["head"],r,1.15*r)
    focus = pose.get("focus",{})
    if focus.get("clipped") and focus["state"] in ("inside","partial"):
        a,b,c,d = focus["box"]
        zones["focus"] = bounds(((a+c)/2,(b+d)/2), (c-a)*.35, (d-b)*.45)
    else:
        zones["focus"] = dict(state=focus.get("state","unavailable"))
    return zones


def describe(frame, zone, light):
    a,b,c,d = zone["box"]
    tile = cv.resize(frame[b:d,a:c], (28,28), interpolation=cv.INTER_AREA)
    gray = cv.cvtColor(tile,cv.COLOR_BGR2GRAY)
    lab = cv.cvtColor(tile,cv.COLOR_BGR2YCrCb)
    edge = cv.Canny(gray,30,80)
    profile = np.percentile(gray,[20,50,80])-light
    zone.update(tone=np.round(profile,1).tolist(),
                chroma=np.round(lab[:,:,1:].mean(axis=(0,1)),1).tolist(),
                texture=round(float(gray.std()),2),
                edges=round(float(np.mean(edge>0)),3))


def difference(a,b):
    # Robust to uniform brightness shifts. This is a distance, not a visibility fraction.
    luma = np.mean(np.abs(np.subtract(a["tone"], b["tone"])))
    chroma = np.linalg.norm(np.subtract(a["chroma"], b["chroma"]))
    return round(float(luma+1.25*chroma+.5*abs(a["texture"]-b["texture"])
                       +40*abs(a["edges"]-b["edges"])),1)


def points(image, rect, limit, background=False):
    x,y,w,h = [round(k/2) for k in rect]
    if background:
        mask = np.full_like(image,255)
        mask[y:h,x:w] = 0
        return cv.goodFeaturesToTrack(image,limit,.012,6,mask=mask)
    pts = cv.goodFeaturesToTrack(image[y:h,x:w],limit,.012,3)
    return None if pts is None else pts + np.float32([x,y])


def motion(previous, current, old, now, hull):
    # Estimate global camera motion away from the target. Compare regional LK
    # tracks with both the background transform and each projected region.
    groups = {"background":points(previous,hull,96,True)}
    for name, z in old.items():
        if z["state"]=="sample" and now.get(name,{}).get("state")=="sample":
            groups[name] = points(previous,z["box"],30)
    sets = [(k,p) for k,p in groups.items() if p is not None and len(p)>=4]
    if not sets:
        return
    src = np.vstack([p for _,p in sets])
    opts = dict(winSize=(17,17),maxLevel=3)
    dst, ok, err = cv.calcOpticalFlowPyrLK(previous,current,src,None,**opts)
    back, rev, _ = cv.calcOpticalFlowPyrLK(current,previous,dst,None,**opts)
    valid = ((ok & rev).ravel().astype(bool) & (err.ravel()<24)
             & (np.linalg.norm(back[:,0]-src[:,0],axis=1)<1.5))
    mat = None
    start = 0
    for name, pts in sets:
        end = start+len(pts)
        keep = valid[start:end]
        a, b = src[start:end,0][keep], dst[start:end,0][keep]
        start = end
        if name=="background":
            if len(a)>=12:
                fit, mask = cv.estimateAffinePartial2D(a,b,method=cv.RANSAC,ransacReprojThreshold=2.)
                if fit is not None and int(mask.sum())>=max(10,len(a)*.55):
                    mat = fit
            continue
        z = now[name]
        x,y,u,v = z["box"]
        inside = (b[:,0]*2>=x)&(b[:,0]*2<u)&(b[:,1]*2>=y)&(b[:,1]*2<v)
        z.update(features=len(pts), retained=int(inside.sum()))
        if len(a)<4:
            continue
        if mat is not None:
            bg = a@mat[:,:2].T+mat[:,2]
            z["background_delta"] = round(float(np.median(np.linalg.norm(bg-b,axis=1))*2),1)
        old_box = old[name]["box"]
        expected = np.subtract(z["box"],old_box).reshape(2,2).mean(axis=0)
        z["projection_delta"] = round(float(np.linalg.norm(2*np.median(b-a,axis=0)-expected)),1)


def measure(segment, tracking, image):
    last = None
    block = 0
    measured = []
    for j, row in enumerate(tracking["rows"]):
        pose = segment["raw_projection"][j]
        if pose["target"]["state"] not in ("inside","partial"):
            last = None
            block += 1
            continue
        # Never use interpolated tracking points as independent measurements.
        if row["state"] in ("interpolated","unsampled"):
            continue
        if row["state"]=="excluded" and j % max(1,segment["fps"]//60):
            continue
        zones = regions(pose,row)
        frame = image(row["raw"])
        gray = cv.cvtColor(cv.resize(frame,(960,540),interpolation=cv.INTER_AREA),cv.COLOR_BGR2GRAY)
        light = float(np.median(gray[::6,::6]))
        for zone in zones.values():
            if zone["state"]=="sample":
                describe(frame,zone,light)
        sample = dict(raw=row["raw"], block=block, track=row["state"], reason=row.get("reason"),
                      light=light, zones=zones)
        if last:
            old, previous, hull = last
            delta = (sample["raw"]-old["raw"])/segment["fps"]
            if delta<=.075:
                motion(previous,gray,old["zones"],zones,hull)
                sample["flow_from"] = old["raw"]
                sample["light_shift"] = round(light-old["light"],1)
        if not last or (sample["raw"]-last[0]["raw"])/segment["fps"]>=.04:
            last = sample,gray,pose["target"]["clipped"]
        measured.append(sample)
    return measured


def local_flags(z, reference):
    if z["state"]!="sample":
        return
    if reference.get("state")=="sample":
        z["change"] = difference(z,reference)
    a,b,c,d = z["box"]
    scale = min(c-a,d-b)
    delta = z.get("projection_delta")
    bg = z.get("background_delta")
    good = z.get("features",0)>=6
    retained = z.get("retained",0)/max(1,z.get("features",0))
    flags = []
    if good and retained < .32:
        flags.append("loss")
    if delta is not None:
        if good and retained>=.55 and delta < max(4,scale*.23):
            flags.append("follows")
        if bg is not None and bg < max(4,scale*.08) and delta > max(9,scale*.23,2*bg):
            flags.append("background")
        elif bg is not None and delta>max(9,scale*.3) and bg>max(7,scale*.16):
            flags.append("relative_motion")
    if z.get("change",0)>42:
        flags.append("appearance")
    if z["texture"]<4 and z["edges"]<.015:
        flags.append("flat")
    z["flags"] = flags


def compare(rows, fps, policy):
    # Compare against nearby tracked samples, not missing or interpolated frames.
    # Look ahead for an entrance which has no previous clean frame.
    for i, row in enumerate(rows):
        ref = None
        for step in (-1,1):
            for j in range(i+step,len(rows) if step>0 else -1,step):
                other = rows[j]
                distance = abs(row["raw"]-other["raw"])/fps
                if distance>.45 or other["block"]!=row["block"]:
                    break
                if other["track"]=="tracked":
                    ref = other
                    if distance>=.065:
                        break
            if ref:
                break
        if ref:
            row["reference"] = ref["raw"]
        zones = row["zones"]
        signals = {}
        for name,z in zones.items():
            local_flags(z,ref["zones"].get(name,{}) if ref else {})
            signals[name] = set(z.get("flags",[]))
        row["unmeasured"] = [k for k in policy["protected"] if zones[k]["state"]!="sample"]
        row["protected_changes"] = [k for k in policy["protected"]
            if signals[k] & {"loss","relative_motion","background"} and "appearance" in signals[k]]
        row["follows"] = [k for k in BODY if "follows" in signals[k]]
        row["background"] = [k for k in ("head",*BODY) if "background" in signals[k]]
        row["changed"] = [k for k in ("head",*BODY) if "appearance" in signals[k]]
        if zones["head"]["state"]=="tiny" or all(zones[k]["state"]=="tiny" for k in BODY):
            row["signal"] = "small"
        elif abs(row.get("light_shift",0))>42:
            row["signal"] = "light_change"
        elif row["track"] not in SUPPORTED:
            row["signal"] = "head_gap" if zones["head"]["state"]=="sample" else "no_head"
        elif row["protected_changes"]:
            row["signal"] = "regional_change"
        else:
            row["signal"] = "observed"


def explain(group, before, after, policy):
    # Evidence first. Intent can qualify a candidate but cannot create one.
    signal = group[0]["signal"]
    metrics = dict(background=sum(len(x["background"])>=2 for x in group),
                   body_support=sum(len(x["follows"])>=2 for x in group),
                   changed=sum(len(x["changed"])>=2 for x in group),
                   lost_features=sum("loss" in x["zones"]["head"].get("flags",[]) for x in group),
                   tracked_before=len(before), tracked_after=len(after))
    design = policy["allowances"]
    n = len(group)
    if signal=="head_gap":
        environment = metrics["background"]>=2 and metrics["changed"]>=2
        local = (metrics["body_support"]>=max(2,n*.5) and metrics["background"]==0
                 and (metrics["lost_features"] or any(x["reason"]=="appearance_change" for x in group)))
        if environment and len(after)>=2 and not before and "entry_reveal" in design:
            hint = "entry_candidate"
        elif environment:
            hint = "environment_candidate"
        elif local and len(before)>=2 and len(after)>=2 and "action_cover" in design:
            hint = "action_candidate"
        elif local:
            hint = "local_candidate"
        else:
            hint = "unknown"
    else:
        hint = signal
    return dict(start=group[0]["raw"], last=group[-1]["raw"], samples=n,
                hint=hint, evidence=metrics,
                affected=sorted({k for x in group for k in x["protected_changes"]}),
                reasons=dict(Counter(x["reason"] for x in group if x["reason"])))


def summarize(rows, fps, policy):
    compare(rows,fps,policy)
    events = []
    i = 0
    while i<len(rows):
        start = i
        item = rows[i]
        i += 1
        while i<len(rows) and rows[i]["block"]==item["block"] and rows[i]["signal"]==item["signal"]:
            i += 1
        if item["signal"]=="observed":
            continue
        def support(idx, step):
            window = []
            edge = rows[idx-step]["raw"]
            while 0<=idx<len(rows):
                q = rows[idx]
                if (q["block"]!=item["block"] or q["track"] not in SUPPORTED
                        or abs(q["raw"]-edge)>.15*fps):
                    break
                window.append(q)
                idx += step
            return window
        event = explain(rows[start:i],support(start-1,-1),support(i,1),policy)
        if event["hint"]=="entry_candidate" and (start!=0 or item["block"]!=0):
            event["hint"] = "environment_candidate"
        events.append(event)
    return events


def analyze(segment, tracking, policy, image):
    rows = measure(segment,tracking,image)
    events = summarize(rows,segment["fps"],policy)
    coverage = {k:dict(Counter(x["zones"][k]["state"] for x in rows)) for k in policy["protected"]}
    return dict(samples=rows, events=events, coverage=coverage,
                signals=dict(Counter(x["signal"] for x in rows)))
