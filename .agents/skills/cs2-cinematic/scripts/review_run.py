"""Attach optional recorded-camera evidence and build the offline review queue."""
from collections import Counter
from math import floor,ceil
from pathlib import Path
import json
import setup_env as setup
import review_events as ev
from cutlist import RATE,require


def validate(report,extra,schema):
    require(extra.get("schema")==schema and report.get("storyboard")
            and extra.get("storyboard")==report["storyboard"] and extra.get("round")==report["round"],
            "质检报告的格式、回合或分镜版本不一致。")


def indexed(report,extra,geometry):
    if extra is None:
        return {}
    if geometry:
        validate(report,extra,"cs2-clearance/1")
        require(extra["mode"]=="recorded","几何融合仅接受实录报告。")
    else:
        validate(report,extra,"cs2-occlusion-evidence/1")
        require(extra["resolution"]==[1920,1080],"遮挡报告尺寸不匹配。")
    clips={c["index"]:c for c in report["clips"]}
    found={}
    for s in extra["shots" if geometry else "segments"]:
        i=s["index"]
        require(i in clips and i not in found,"质检片段缺失或重复。")
        c=clips[i]
        require(all(c[k]==s[k] for k in ("shot","source","kind","first","fps"))
                and s["expected" if geometry else "count"]==c["count"],"原片或检查区间不一致。")
        if geometry:
            require(c["mask_mode"]=="recorded" and s["origin"]==c["origin"],"相机实录时钟不匹配。")
        else:
            require(c["mask_mode"]==s["mode"],"遮挡证据类型不符。")
        if c["mask_mode"]=="recorded":
            require(c.get("keys_digest") and c["keys_digest"]==s.get("keys_digest"),"相机轨迹已改变。")
        found[i]=s
    required={i for i,c in clips.items() if not geometry or c["mask_mode"]=="recorded"}
    require(set(found)==required,"质检报告未覆盖全部匹配片段。")
    return found


def window(c,interval):
    a,b=interval
    require(c["first"]<=a<=b<c["first"]+c["count"],"外部证据超出原片范围。")
    return a,b


def extra_events(c,geometry,occlusion):
    if geometry:
        if not geometry["complete"]:
            yield ev.event("geometry",c["first"],c["first"]+c["count"]-1,"uncertain","incomplete")
        for e in geometry["events"]:
            label=e["label"].split(".")[-1]
            level=("priority" if label in {"inside_proxy","near_clip","below"} else
                   "review" if label in {"grazing","margin","close"} else
                   "context" if label=="low" else "uncertain")
            def pos(v,rounder):
                if "raw" in v:
                    return v["raw"]
                return rounder((v["tick"]-c["origin"])*c["fps"]/RATE)
            a,b=window(c,(pos(e["first"],floor),pos(e["last"],ceil)))
            yield ev.event("geometry",a,b,level,label,detail=e["label"])
    if occlusion:
        for e in occlusion.get("events",[]):
            hint=e["hint"]
            level=("review" if hint in {"environment_candidate","local_candidate"} else
                   "context" if hint in {"entry_candidate","action_candidate","regional_change"} else "uncertain")
            a,b=window(c,(e["start"],e["last"]))
            yield ev.event("occlusion",a,b,level,hint)


def queue(events,fps):
    # Bundle nearby review requests only. Keep the underlying independent
    # region observations accessible, including all contextual observations.
    groups=[]
    for i,e in sorted(enumerate(events),key=lambda t:t[1]["start"]):
        if e["level"] not in ("priority","review"):
            continue
        if not groups or e["start"]-groups[-1]["last"]>round(fps*.08):
            groups.append(dict(start=e["start"],last=e["last"],level=e["level"],events=[],reasons=[]))
        g=groups[-1]
        g["last"]=max(g["last"],e["last"])
        g["events"].append(i)
        g["reasons"]=list(dict.fromkeys(g["reasons"]+e["reasons"]))
        if e["level"]=="priority":
            g["level"]="priority"
    return groups


def build(report,geometry=None,occlusion=None):
    geo=indexed(report,geometry,True)
    occ=indexed(report,occlusion,False)
    clips=[]
    total=Counter()
    levels=Counter()
    for c in report["clips"]:
        i=c["index"]
        events=ev.analyze(c)
        events.extend(extra_events(c,geo.get(i),occ.get(i)))
        result=ev.finalize(c,events)
        result["queue"]=queue(result["events"],c["fps"])
        result["candidates"]=c["local"]["counts"].get("candidate",0)
        total.update(result["counts"])
        levels.update(w["level"] for w in result["queue"])
        clips.append(result)
    return dict(schema="cs2-review/1",round=report["round"],sha256=report["sha256"],
                storyboard=report["storyboard"],geometry=geometry is not None,
                occlusion=occlusion is not None,counts=dict(total),windows=dict(levels),clips=clips)


def save(report,dest,geometry=None,occlusion=None):
    import review_view
    result=build(report,geometry,occlusion)
    html=review_view.page(report,result)
    setup.commit(dest/"review.json",json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(",",":")))
    setup.commit(dest/"review.html",html)
    print("视觉复核",dest/"review.html",flush=True)
    return result
