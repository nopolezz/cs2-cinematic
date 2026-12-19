"""Design projections and capture-based estimates, never substituted for one another."""
from collections import Counter
from pathlib import Path
import json
import subprocess as sp

import capture
import consistency
import projection as geo
import setup_env as setup
import storyboard
from cutlist import require, RATE


def design(plan,board,jobs):
    storyboard.check(plan,board)
    by_id={s["id"]:s for s in plan["shots"]}
    rows=[]
    for job in jobs:
        for sid in job["shots"]:
            shot=by_id[sid]
            if shot["kind"]=="pov":
                continue
            keys=capture.camera(job["job"]["keys"],None,job["job"]["begin"],job["job"]["end"])
            row=geo.preview(shot,keys)
            row["keys_digest"]=storyboard.digest(keys)
            rows.append(row)
    return dict(schema="cs2-projection-design/1",storyboard=board["digest"],shots=rows)


def evidence(local,plan,s,c):
    # Source integrity errors are not equivalent to a missing legacy record.
    if c["legacy"]:
        return "archive",None
    record=consistency.record_for(local,c)
    if not record:
        return "missing",None
    job=record["job"]
    sel=record["selection"]
    require(sel in (s["id"],s["source"]) and c["source"].startswith(sel+"-")
            and record["sha256"]==plan["sha256"] and job["fps"]==c["fps"]
            and job["name"]==plan["player"]["name"].strip().lower()
            and (not job.get("steam") or job["steam"]==plan["player"]["id"])
            and (local/"takes"/c["source"]/"raw"/"take0000").resolve()==Path(c["path"]).resolve(),
            s["id"]+" 录制证据与时间线不匹配。")
    origin=[int(e.split()[1]) for e in record["events"] if e.startswith("START ")]
    require(origin==[c["origin"]] and c["first"]+c["count"]<=record["usable_source_frames"],
            s["id"]+" 原片起点或可用帧数不匹配。")
    require((s["kind"]=="pov")== (not job["keys"]),s["id"]+" 录制视角与计划不符。")
    if s["kind"]=="pov":
        return "pov",None
    keys=capture.camera(job["keys"],None,job["begin"],job["end"])
    return "recorded",keys


def build(plan,board,tl,local,preview):
    storyboard.check(plan,board)
    require(board["digest"]==tl["storyboard"]["digest"]==preview["storyboard"]
            and plan["sha256"]==tl["sha256"] and plan["round"]==tl["round"]
            and tl["fps"]==geo.FPS,"分镜、机位或时间线串版。")
    index={s["id"]:s for s in plan["shots"]}
    required=[s["id"] for s in board["shots"] if s["level"]!="optional"]
    require(list(dict.fromkeys(c["shot"] for c in tl["clips"]))==required,"入剪顺序与分镜不符。")
    cursor=0
    segments=[]
    ownership={}
    previews={p["shot"]:p for p in preview["shots"]}
    for i,c in enumerate(tl["clips"],1):
        geo.check_clock(c,cursor)
        cursor=c["b"]
        s=index[c["shot"]]
        require(s["kind"]==c["kind"],s["id"]+" 镜头类型不匹配。")
        mode,keys=evidence(local,plan,s,c)
        if c["kind"]=="pov":
            mode="pov"
        actors=geo.tracks(s)
        frames=[geo.clock(c,n) for n in range(c["n"])]
        events={k:geo.frame_for_tick(c,int(k)) for k in c["moments"]}
        for tick in c["hits"]:
            require(str(tick) not in ownership and str(tick) in events,"击杀事件缺失或重复。")
            ownership[str(tick)]=events[str(tick)]
        entry=dict(index=i,shot=c["shot"],kind=c["kind"],mode=mode,source=c["source"],legacy=c["legacy"],
                   origin=c["origin"],first=c["first"],count=c["count"],fps=c["fps"],events=events,
                   a=c["a"],b=c["b"],lo=c["lo"],hi=c["hi"],frames=frames,
                   target=s["target"],focus=s.get("focus"),event_tick=s["event_tick"])
        if keys:
            # Project all raw samples, including those omitted by a short shutter.
            projections=[geo.project(s,actors,keys,c["origin"]+raw*RATE/c["fps"])
                         for raw in range(c["first"],c["first"]+c["count"])]
            entry["raw_projection"]=projections
            entry["states"]=dict(Counter(p["target"]["state"] for p in projections))
            entry["keys_digest"]=storyboard.digest(keys)
            if c["shot"] in previews:
                entry["same_keys"]=entry["keys_digest"]==previews[c["shot"]]["keys_digest"]
        segments.append(entry)
    require(cursor==tl["frames"] and ownership=={str(k):v for k,v in tl["kills"].items()}
            and list(ownership)==[str(x["tick"]) for x in plan["kills"]],"投影时钟与击杀事件不符。")
    return dict(schema="cs2-projection/1",round=tl["round"],storyboard=board["digest"],version=board["version"],
                resolution=[geo.WIDTH,geo.HEIGHT],fps=geo.FPS,tick_rate=RATE,frames=cursor,
                fov_basis="4:3 estimated",kills=ownership,design=preview,segments=segments)


def snapshots(media,dest,tl,r):
    # Extract display frames by exact decoder index. Only fresh collector paths are used.
    for c,entry in zip(tl["clips"],r["segments"]):
        if entry["mode"]!="recorded":
            continue
        indices={int(c["n"]*.2),c["n"]//2,int(c["n"]*.8),*c["moments"].values()}
        event=geo.frame_for_tick(c,entry["event_tick"])
        if event is not None:
            indices.add(event-c["a"])
        wanted={entry["frames"][n]["raw"]:n for n in sorted(indices)}
        expr="+".join(f"eq(n,{n})" for n in sorted(wanted))
        stem="raw-%03d-"%entry["index"]
        sp.run([media/"ffmpeg.exe","-v","error","-nostdin","-n","-xerror","-threads","4",
                "-i",Path(c["path"])/"video.mp4","-an","-vf",f"select='{expr}',scale=960:540:flags=area",
                "-fps_mode","passthrough","-frames:v",str(len(wanted)),"-q:v","2",dest/(stem+"%02d.jpg")],
               check=True,timeout=160)
        entry["samples"]=[]
        for j,raw in enumerate(sorted(wanted),1):
            file=stem+f"{j:02d}.jpg"
            require((dest/file).stat().st_size>0,"原片抽样缺帧。")
            entry["samples"].append(dict(file=file,local=wanted[raw]))


def save_json(path,data):
    setup.commit(path,json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")))


def run(media,local,cfg,dest,plan,board,tl,batch_report,tracking=False,occlusion=False,clearance=False):
    import projection_view
    if batch_report is None or clearance:
        import navmesh,probes
        paths=probes.locations(setup.ROOT,cfg)
        floor,msg=navmesh.load(paths["cs2"],plan["map"])
    if batch_report is not None:
        consistency.chosen_jobs(plan,board,batch_report)
        jobs=batch_report["jobs"]
    else:
        import batch
        jobs=batch.prepare(plan,None,floor,board=board)
    r=build(plan,board,tl,local,design(plan,board,jobs))
    if clearance:
        import clearance_run
        clearance_run.save(dest,clearance_run.recorded(plan,board,tl,local,r,floor,msg))
        return
    snapshots(media,dest,tl,r)
    save_json(dest/"projection.json",r)
    setup.commit(dest/"projection.html",projection_view.page(r))
    print("主体投影",dest/"projection.html",flush=True)
    if tracking or occlusion:
        import tracking_run
        evidence=tracking_run.run(local,dest,r,board if occlusion else None)
        if occlusion:
            import occlusion_view
            occlusion_view.save(media,dest,tl,r,evidence)
