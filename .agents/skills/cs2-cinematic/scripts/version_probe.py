"""Paired measurement with original media and actual camera records only."""
from pathlib import Path
from collections import Counter
import subprocess as sp

import clearance_run
import consistency
import projection
import projection_run
import review_run
import source_metrics
import source_qc
import storyboard
import structure_run
import tracking_run
import version_pairs
from cutlist import RATE,FPS,require


def segment(local,plan,c,s,clock,side):
    mode,keys=projection_run.evidence(local,plan,s,c)
    part={k:c[k] for k in ("source","first","count","fps","shot","kind","origin","a","b")}
    part.update(mode=mode,index=side,target=s["target"],focus=s.get("focus"),event_tick=s["event_tick"],
                events={str(e["tick"]):e["output"] for e in clock["events"]},
                frames=[dict(frame=f[0],raw=f[side]) for f in clock["frames"]])
    if keys:
        actors=projection.tracks(s)
        part["keys_digest"]=storyboard.digest(keys)
        part["raw_projection"]=[projection.project(s,actors,keys,c["origin"]+n*RATE/c["fps"])
                                for n in range(c["first"],c["first"]+c["count"])]
    return part


def points(p,name):
    marks=p["target"].get("marks",{})
    if name=="focus":
        return [p.get("focus",{}).get("marks",{}).get("chest")]
    if name=="shoulders":
        return [marks.get("left"),marks.get("right")]
    if name=="torso":
        return [marks.get("chest"),marks.get("hip")]
    return [marks.get(name)]


def composition(part,occ):
    zones=occ["policy"]["protected"]
    counts=Counter()
    if not zones or not part.get("raw_projection"):
        return {}
    for p in part["raw_projection"]:
        pts=[v for name in zones for v in points(p,name)]
        counts["total"]+=1
        if p.get("camera_held") or not all(pts):
            counts["unknown"]+=1
        elif not all(0<=x<1920 and 0<=y<1080 for x,y in pts):
            counts["outside"]+=1
        elif not all(57.6<=x<1862.4 and 32.4<=y<1047.6 for x,y in pts):
            counts["edge"]+=1
        else:
            counts["inside"]+=1
    return dict(counts)


def snapshots(media,dest,c,clock,side):
    frames=clock["frames"]
    wanted={int((len(frames)-1)*v) for v in (.15,.5,.85)}
    core=[e for e in clock["events"] if {"kill","shot","moment"}.intersection(e["kinds"])]
    wanted.update(e["output"]-c["a"] for e in (core or clock["events"][:1]))
    rows=[frames[n] for n in sorted(wanted)]
    raw=sorted({f[side] for f in rows})
    stem="AB"[side-1]
    expr="+".join("eq(n,%d)"%k for k in raw)
    sp.run([media/"ffmpeg.exe","-nostdin","-v","error","-n","-xerror","-threads","4",
            "-i",Path(c["path"])/"video.mp4","-an","-vf",f"select='{expr}',scale=960:540:flags=area",
            "-fps_mode","passthrough","-frames:v",str(len(raw)),"-q:v","2",dest/(stem+"-%03d.jpg")],
           check=True,timeout=160)
    result=[]
    for f in rows:
        file=f"{stem}-{raw.index(f[side])+1:03}.jpg"
        require((dest/file).stat().st_size>0,"缺少同时间点预览。")
        result.append(dict(file=dest.name+"/"+file,raw=f[side],output=f[0]))
    return result


def facts(media,local,plan,board,pair,floor,msg,dest):
    i,a,b,s,d,clock=pair
    clips=[a,b]
    tl=dict(clips=clips,round=plan["round"],sha256=plan["sha256"],fps=FPS,storyboard=dict(digest=board["digest"]))
    parts=[segment(local,plan,c,s,clock,k) for k,c in enumerate(clips,1)]
    proj=dict(schema="cs2-projection/1",segments=parts,round=plan["round"],storyboard=board["digest"],
              resolution=[1920,1080],fps=FPS,tick_rate=RATE)
    geometry=clearance_run.recorded(plan,board,tl,local,proj,floor,msg)
    tracking,occ=tracking_run.inspect(local,proj,board)
    movement=structure_run.scan(media,local,plan,tl,True)
    report=review_run.build(movement,geometry,occ)
    versions=[]
    for k,(c,p,t,o,m,r) in enumerate(zip(clips,parts,tracking["segments"],occ["segments"],
                                        movement["clips"],report["clips"],strict=True),1):
        require(t["source"]==c["source"] and t["index"]==k and m["origin"]==c["origin"]
                and t.get("keys_digest")==p.get("keys_digest"),"追踪机位或时间线有误。")
        folder=Path(c["path"])
        scan=source_metrics.scan(media,folder)
        require(scan["fps"]==c["fps"],"录制帧率有误。")
        qc=source_qc.evaluate(scan,c["first"],c["first"]+c["count"],c["kind"],source_qc.flash_ranges(plan,c))
        record=consistency.record_for(local,c)
        state,reason=consistency.camera_status(plan,s,d,record)
        media_ids=version_pairs.fingerprints(folder)
        version=dict(source=c["source"],origin=c["origin"],fps=c["fps"],first=c["first"],count=c["count"],
                     media=media_ids,record_digest=storyboard.digest(record),keys_digest=p.get("keys_digest"),
                     camera=state,camera_note=reason,qc=qc,motion=m["motion"]["states"],events=r["events"],
                     tracking=t.get("counts",{}),protected=o["policy"]["protected"],coverage=o.get("coverage",{}),
                     framing=composition(p,o),images=snapshots(media,dest,c,clock,k))
        version["id"]=storyboard.digest({x:version[x] for x in ("source","record_digest","media","first","count")})
        versions.append(version)
    return dict(index=i,shot=s["id"],kind=s["kind"],purpose=d["purpose"],locks=d["locks"],
                a=a["a"],b=a["b"],lo=a["lo"],hi=a["hi"],clock=clock,versions=versions)
