"""03-3-C/D. Check the selected intervals and joins, without grading style."""
from itertools import groupby, pairwise

import consistency
import projection
import projection_run
import sequence
import source_qc_view
import review_view
import storyboard
from cutlist import require, FPS, RATE


def check_sources(tl,qc):
    if qc is None:
        return [None]*len(tl["clips"])
    require(qc["schema"]=="cs2-source-qc/1" and qc["sha256"]==tl["sha256"]
            and qc["round"]==tl["round"] and qc["storyboard"]==tl["storyboard"]["digest"]
            and len(qc["clips"])==len(tl["clips"]),"原片质检与本次时间线不匹配。")
    sources={v["id"]:v for v in qc["sources"]}
    require(len(sources)==len(qc["sources"]),"原片质检编号重复。")
    for i,(c,q) in enumerate(zip(tl["clips"],qc["clips"]),1):
        s=sources[q["source"]]
        require(s["selected"] and s["name"]==c["source"] and q["index"]==i
                and (q["shot"],q["kind"],q["start"],q["end"])==
                    (c["shot"],c["kind"],c["first"],c["first"]+c["count"])
                and (s.get("fps")==c["fps"] or q["status"]=="error" and "error" in s),
                "原片质检指向其他镜头或区间。")
    return qc["clips"]


def check_motion(tl,review,motion):
    if review is None and motion is None:
        return [None]*len(tl["clips"])
    require(review and motion and review["schema"]=="cs2-review/1" and motion["schema"]=="cs2-motion/2"
            and len(review["clips"])==len(motion["clips"])==len(tl["clips"])
            and all(r["round"]==tl["round"] and r["sha256"]==tl["sha256"]
                    and r["storyboard"]==tl["storyboard"]["digest"] for r in (review,motion)),
            "视觉复核报告缺失或版本不匹配。")
    for i,(c,r,m) in enumerate(zip(tl["clips"],review["clips"],motion["clips"]),1):
        require(i==r["index"]==m["index"] and r["mask"]==m["mask_mode"]
                and all(c[k]==r[k]==m[k] for k in ("source","shot","first","count","fps"))
                and all(m[k]==c[k] for k in ("origin","kind","a","b","legacy")),
                "运动证据对应其他来源、时钟或切点，请重新核对本版素材。")
        for e in r["events"]:
            require(c["first"]<=e["start"]<=e["last"]<c["first"]+c["count"],
                    "视觉证据超出原片范围。")
    return review["clips"]


def join(a,b,previous):
    gap=b["lo"]-a["hi"]
    linked=sequence.related(a,b)
    combat=sequence.family(a)==sequence.family(b)=="combat"
    same=a["source"]==b["source"] and a["origin"]==b["origin"] and a["fps"]==b["fps"]
    direct=previous.get("direct_next")==b["shot"] and combat
    speed_out=(a["edges"][-1]-a["edges"][-2])*FPS/a["fps"]
    speed_in=b["edges"][1]*FPS/b["fps"]
    planned="sequence" in a and "sequence" in b and a["sequence"]["id"]==b["sequence"]["id"]
    continuous=(direct or linked or planned or (same and combat and abs(gap)<=8))
    flags=[]
    if same and a["first"]==b["first"] and a["count"]==b["count"]:
        flags.append(("review","repeat","相邻镜头完整重复同一段原片，请确认是否为回放。"))
    elif gap < -1:
        if direct or same and combat:
            flags.append(("review","rewind","连续交火时间倒回，检查是否重复播放。"))
        else:
            flags.append(("info","insert","跨段时间倒回，保留原有编排。"))
    elif gap>1 and combat and (direct or planned or same and gap<=8):
        flags.append(("review","skip","连续交火存在时间跳跃，请检查有无漏掉动作。"))
    if continuous and abs(gap)<=1 and max(speed_in,speed_out)>=4*min(speed_in,speed_out):
        flags.append(("review","speed","连续动作切点两侧速度相差至少四倍。"))
    if previous.get("direct_next") and a["shot"]!=b["shot"] and previous["direct_next"]!=b["shot"]:
        flags.append(("error","next","违反指定的下一镜头。"))
    return dict(left=a["shot"],right=b["shot"],frame=b["a"],gap_ticks=round(gap,4),
                speed=[round(speed_out,4),round(speed_in,4)],linked=linked),flags


def outside_run(c,s,keys):
    # Only estimate extended absence. Do not penalize leg crops or brief entrances.
    actors=projection.tracks(s)
    streak=0
    for f in range(c["first"],c["first"]+c["count"],c["fps"]//24):
        p=projection.project(s,actors,keys,c["origin"]+f*RATE/c["fps"])
        if not p.get("camera_held") and p["target"]["state"] in ("behind","offscreen"):
            streak+=1
            if streak>=10:
                return f-9*(c["fps"]//24)
        else:
            streak=0
    return None


def camera(local,plan,s,d,c,m,flag):
    if c["legacy"]:
        return "archive"
    rec=consistency.record_for(local,c)
    if rec is None:
        flag("review","missing","找不到实录记录，无法核对机位。")
        return "missing"
    state,note=consistency.camera_status(plan,s,d,rec)
    if state=="error":
        flag("error","camera",note)
        return state
    try:
        mode,keys=projection_run.evidence(local,plan,s,c)
    except ValueError as exc:
        flag("error","source",str(exc))
        return "error"
    if m:
        require(mode==m["mask_mode"] and (not keys or storyboard.digest(keys)==m["keys_digest"]),
                "实录机位与运动证据不匹配。")
    if keys:
        raw=outside_run(c,s,keys)
        if raw is not None:
            flag("review","outside","主体投影连续约 0.4 秒在画外，请复看实际画面。",raw)
    return state


def visual(q,r,c,flag):
    if q:
        for item in q["issues"]:
            code=item["code"]
            if item["severity"]=="error":
                flag("error",code,"原片异常 · "+source_qc_view.CODES.get(code,code),item["start"])
            elif item["severity"]=="review" and code in ("freeze","panel","black","missing_audio","short"):
                flag("review",code,"复看原片 · "+source_qc_view.CODES.get(code,code),item["start"])
    if r:
        for e in r["events"]:
            if e["level"] not in ("priority","review"):
                continue
            reasons=e["reasons"]
            if e["level"]=="priority" or "edge_black" in reasons or ("environment_candidate" in reasons and
                    e["last"]-e["start"]+1>=c["fps"]*.25):
                detail="、".join(review_view.REASONS.get(x,x) for x in reasons)
                flag("review","visual","核对画面 · "+detail,e["start"])


def build(plan,board,tl,local,qc=None,review=None,motion=None):
    storyboard.check(plan,board)
    require(tl["schema"]=="cs2-edit/1" and tl["round"]==plan["round"] and tl["sha256"]==plan["sha256"]
            and tl["storyboard"]["digest"]==board["digest"] and plan["tick_rate"]==RATE,
            "分镜、时间线和 Demo 必须同版。")
    clips=tl["clips"]
    shots={s["id"]:s for s in plan["shots"]}
    choices={d["id"]:d for d in board["shots"] if d["level"]!="optional"}
    require(clips and all(c["shot"] in shots and c["shot"] in choices for c in clips),"含未选用或未知镜号。")
    checks=check_sources(tl,qc)
    events=check_motion(tl,review,motion)
    issues=[]
    segments=[]
    joins=[]
    hits={}
    def note(i,level,code,message,raw=None):
        c=clips[i-1]
        frame=c["a"] if raw is None else projection.frame_for_source(c,raw)
        issues.append(dict(index=i,shot=c["shot"],level=level,code=code,message=message,
                           frame=frame if frame is not None else c["a"],raw=raw))
    if tl["fps"]!=FPS:
        note(1,"error","fps","成片时间线不是 120 fps。")
    order=[sid for sid,_ in groupby(c["shot"] for c in clips)]
    if order!=list(choices):
        note(1,"error","order","镜头缺失、顺序变化或重复入剪。")
    cursor=0
    for i,(c,q,r) in enumerate(zip(clips,checks,events,strict=True),1):
        sid=c["shot"]
        d,s=choices[sid],shots[sid]
        def flag(*args):
            note(i,*args)
        if c["kind"]!=s["kind"] or d["target"]!=s["target"]:
            flag("error","role","视角或主体不符合确认分镜。")
        try:
            projection.check_clock(c,cursor)
        except ValueError as exc:
            flag("error","clock",str(exc))
            # Do not compute frame positions from a broken sampling clock.
            segments.append(dict(index=i,shot=sid,camera="unchecked"))
            cursor=c["b"]
            continue
        cursor=c["b"]
        protection=d.get("protection")
        if c["hits"]!=(protection or {}).get("ticks",[]):
            flag("error","owner","击杀归属或连杀组发生变化。")
        if protection:
            lo,hi=protection["interval"]
            if c["lo"]>lo+.75 or c["hi"]<hi-.75:
                flag("error","trim","关键动作保护区间被剪断。")
        for tick in c["hits"]:
            key=str(tick)
            if key in hits or key not in c["moments"]:
                flag("error","hit","击杀重复或没有落帧。")
            hits[key]=projection.frame_for_tick(c,tick)
        state=camera(local,plan,s,d,c,motion["clips"][i-1] if motion else None,flag)
        visual(q,r,c,flag)
        segments.append(dict(index=i,shot=sid,camera=state,source=c["source"],a=c["a"],b=c["b"]))
    if (cursor!=tl["frames"] or hits!={str(k):v for k,v in tl["kills"].items()}
            or list(hits)!=[str(k["tick"]) for k in plan["kills"]]):
        note(1,"error","timeline","总帧数或击杀列表与计划不符。")
    for i,(a,b) in enumerate(pairwise(clips),2):
        if "unchecked" in (segments[i-2]["camera"],segments[i-1]["camera"]):
            continue
        cut,flags=join(a,b,choices[a["shot"]])
        joins.append(cut)
        for problem in flags:
            note(i,*problem)
    for sid in order:
        d=choices[sid]
        if d["kind"] in ("ally_fall","flash_low","switch") and not any(
                c["shot"]==sid and c["lo"]<=d["event_tick"]<c["hi"] for c in clips):
            note(next(z["index"] for z in segments if z["shot"]==sid),"review","event",
                 "预期动作时刻没有落在该镜头中，确认是否主动提前切走。")
    levels={x["level"] for x in issues}
    return dict(schema="cs2-shot-check/1",round=tl["round"],sha256=tl["sha256"],storyboard=board["digest"],
                timeline=storyboard.digest(consistency.normalized(tl)),segments=segments,cuts=joins,issues=issues,kills=hits,
                status="error" if "error" in levels else "review" if "review" in levels else "clear",
                source_qc=qc is not None,motion=motion is not None,applied=False,record_authorized=False)
