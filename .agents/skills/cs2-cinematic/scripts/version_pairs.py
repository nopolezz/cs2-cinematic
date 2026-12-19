"""03-3-A. Bind the actual edit to local captures, never to a design trajectory."""
from pathlib import Path
import hashlib
import math
import subprocess
from collections import defaultdict
from itertools import groupby

import consistency
import edit
import projection
import setup_env as setup
import source_qc
import storyboard
from cutlist import require, RATE, FPS


def validate(plan,board,tl,repair):
    storyboard.check(plan,board)
    require(tl["schema"]=="cs2-edit/1" and repair["schema"]=="cs2-repair-plan/1"
            and repair["offline_only"] and not repair["record_authorized"] and not repair["applied"]
            and plan["tick_rate"]==RATE and tl["fps"]==FPS and board["stage"]=="review"
            and plan["sha256"]==tl["sha256"]==repair["sha256"]
            and plan["round"]==tl["round"]==repair["round"]
            and board["digest"]==tl["storyboard"]["digest"]==repair["storyboard"],
            "请使用同一 Demo、回合、120 fps 时间线、终版分镜与离线修正预案。")
    clips=tl["clips"]
    required=[d["id"] for d in board["shots"] if d["level"]!="optional"]
    require(len(clips)==len(repair["clips"]) and [sid for sid,_ in groupby(c["shot"] for c in clips)]==required,
            "片段数量或顺序不同。")
    cursor=0
    hits={}
    for i,(c,r) in enumerate(zip(clips,repair["clips"]),1):
        require(i==r["index"] and all(c[k]==r[k] for k in ("source","first","count","fps","shot","kind")),
                "修正预案与实际选片不一致。")
        projection.check_clock(c,cursor)
        cursor=c["b"]
        for tick in c["hits"]:
            key=str(tick)
            require(key not in hits and key in c["moments"],"击杀重复或缺失。")
            hits[key]=projection.frame_for_tick(c,tick)
    require(cursor==tl["frames"] and hits==tl["kills"] and list(hits)==[str(k["tick"]) for k in plan["kills"]],
            "关键击杀或成片长度不符。")


def anchors(c,shot):
    found=defaultdict(set)
    for kind,tick in c.get("rhythm",{}).get("events",[]):
        if c["lo"]<=tick<c["hi"]:
            found[tick].add(kind)
    for tick in c["hits"]:
        found[tick].add("kill")
    for t in c["moments"]:
        found[int(t)].add("moment")
    tick=shot["event_tick"]
    if c["lo"]<=tick<c["hi"]:
        found[tick].add("shot")
    return sorted((t,sorted(k)) for t,k in found.items())


def map_time(c,src,shot):
    """An absolute Demo clock. Never clamp a missing event to the nearest cut."""
    fps=src["fps"]
    require(fps in (240,480) and 0<src["usable"]<=120*fps,"原片规格错误。")
    def pos(tick):
        return (tick-src["origin"])*fps/RATE
    start,end=pos(c["lo"]),pos(c["hi"])
    first,last=math.floor(start+.5),math.floor(end+.5)
    require(0<=first<last<=src["usable"] and last-first>=c["n"],"覆盖不足或无法维持 120 fps。")
    require(min((b-a)*fps/c["fps"] for a,b in zip(c["edges"],c["edges"][1:]))>=.99999,
            "本段变速需要更高的原片帧率。")
    events=[]
    for tick,kinds in anchors(c,shot):
        n=projection.frame_for_tick(c,tick)
        raw=math.floor(pos(tick))
        require(n is not None and first<=raw<last,"关键事件没有可用帧。")
        events.append(dict(tick=tick,kinds=kinds,output=n,raw=raw,
                           reference=math.floor((tick-c["origin"])*c["fps"]/RATE)))
    frames=[]
    for n in range(c["n"]):
        clock=projection.clock(c,n)
        mid=(c["origin"]-src["origin"])*fps/RATE+sum(clock["interval"])*.5*fps/c["fps"]
        raw=math.floor(mid)
        require(first<=raw<last,"成片采样点超出候选区间。")
        frames.append([clock["frame"],clock["raw"],raw])
    return dict(first=first,count=last-first,events=events,frames=frames,
                edge_ms=[round(1000*d/fps,4) for d in (first-start,last-end)],
                max_center_ms=round(max(abs((v+.5)/fps+src["origin"]/RATE-
                           ((u+.5)/c["fps"]+c["origin"]/RATE))*1000 for _,u,v in frames),4))


def fingerprints(folder):
    result={}
    for name in ("video.mp4","audio.wav"):
        path=setup.checked(folder/name)
        h=hashlib.sha256()
        with path.open("rb") as f:
            for block in iter(lambda:f.read(1024*1024),b""):
                h.update(block)
        result[name]=h.hexdigest()
    return result


def baseline(plan,tl,local,media,library):
    pinned={c["shot"]:None if c["legacy"] else c["source"] for c in tl["clips"]}
    sources=edit.collect(plan,local,media,library,pinned)
    for c in tl["clips"]:
        require(any(e["label"]==c["source"] and e["origin"]==c["origin"] and e["fps"]==c["fps"]
                    and e["usable"]>=c["first"]+c["count"] and Path(e["path"]).resolve()==Path(c["path"]).resolve()
                    and ("lo" not in e or e["lo"]-1<=c["lo"]<c["hi"]<=e["hi"]+1)
                    for e in sources.get(c["shot"],[])),"原片或旧库记录已变化，请重新核对 "+c["shot"])


def candidate(plan,shot,name,local,media):
    record=consistency.record_for(local,dict(source=name,legacy=False))
    job=record["job"]
    sel=record["selection"]
    require(sel in (shot["id"],shot["source"]) and name.startswith(sel+"-")
            and record["sha256"]==plan["sha256"] and record.get("preview")
            and record["config"]["exact"] and not record["config"].get("pending")
            and job["name"]==plan["player"]["name"].strip().lower()
            and (not job.get("steam") or job["steam"]==plan["player"]["id"])
            and (shot["kind"]=="pov")== (not job["keys"]),"录制版本、对象或视角不符。")
    if sel!=shot["id"]:
        require(any(t["id"]==sel and shot["id"] in t["shots"] for t in plan["takes"]),"批次不含目标分镜。")
    folder=setup.checked(setup.checked(local/"takes"/name/"raw")/"take0000")
    src=edit.probe_source(media,folder)
    starts=[int(e.split()[1]) for e in record["events"] if e.startswith("START ")]
    count=record["usable_source_frames"]
    require(len(starts)==1 and job["fps"]==src["fps"] and record["source"]["frames"]==src["usable"]
            and src["usable"]-1<=count<=src["usable"],"录制时钟、文件规格或帧数有误。")
    return dict(src,origin=starts[0],usable=count)


FAILURES=(OSError,ValueError,KeyError,TypeError,IndexError,StopIteration,subprocess.SubprocessError)


def pairs(plan,board,tl,repair,local,media,library):
    validate(plan,board,tl,repair)
    baseline(plan,tl,local,media,library)
    shots={s["id"]:s for s in plan["shots"]}
    choices={d["id"]:d for d in board["shots"]}
    # Pin the active version, even when a later capture exists.
    used={Path(c["path"]).resolve() for c in tl["clips"]}
    history=list(source_qc.alternatives(plan,local,used))
    result=[]
    skipped=[]
    inventory=[]
    for i,c in enumerate(tl["clips"],1):
        s=shots[c["shot"]]
        require(c["kind"]==s["kind"],"镜头类型不一致。")
        row={k:c[k] for k in ("source","shot","kind","origin","fps","first","count","a","b")}
        row.update(index=i,alternatives=[],level=repair["clips"][i-1]["level"])
        inventory.append(row)
        for folder,_,name in history:
            if name.split("-")[0] not in (s["id"],s["source"]):
                continue
            row["alternatives"].append(name)
            try:
                src=candidate(plan,s,name,local,media)
                clock=map_time(c,src,s)
                b=dict(c,path=src["path"],source=name,origin=src["origin"],fps=src["fps"],
                       first=clock["first"],count=clock["count"],legacy=False)
                result.append((i,c,b,s,choices[c["shot"]],clock))
            except FAILURES as exc:
                skipped.append(dict(index=i,shot=s["id"],source=name,reason=str(exc)[:200]))
    return inventory,result,skipped
