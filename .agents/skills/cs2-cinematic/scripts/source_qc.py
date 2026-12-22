"""02-A. Read-only source QA on the resolved edit and optionally unused local takes."""
from collections import defaultdict
from pathlib import Path
import math
import re
import subprocess as sp

import numpy as np
import setup_env as setup
import source_metrics
from cutlist import require


def runs(mask,minimum=1):
    edges=np.diff(np.r_[0,np.asarray(mask,dtype=np.int8),0])
    return [(int(a),int(b)) for a,b in zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1))
            if b-a>=minimum]


def db(value):
    return round(20*math.log10(max(1.e-6,float(value))),2)


def median(values):
    return round(float(np.median(values)),3) if len(values) else None


def status(issues):
    levels={x["severity"] for x in issues}
    return "error" if "error" in levels else "review" if "review" in levels else "pass"


def evaluate(m,start,end,kind,flash_windows=()):
    """All intervals use half-open original frame indices. Never test across cuts."""
    fps=m["fps"]
    require(0<=start<end<=m["total"],"入剪区间超出原片")
    v,a=m["video"],m["audio"]
    ix=slice(start,end)
    mad=v["mad"][ix][1:]
    still=mad<.05
    y=v["luma"][ix]
    detail=(v["frame"]>=start)&(v["frame"]<end)
    q,g,ch=(v[k][detail] for k in ("sharp","gradient","chroma"))
    at=v["frame"][detail]
    flags=[]
    def flag(code,lo,hi,severity="review"):
        flags.append(dict(code=code,start=int(lo),end=int(hi),severity=severity))
    for n in m["breaks"]:
        if start<=n<end:
            flag("pts",n,n+1,"error")
    if abs(m["offset"])>=1/fps:
        flag("origin",start,end)
    flash=kind in ("flash_low","blinded")
    def flashed(lo,hi):
        return flash or any(start+lo>=l and start+hi<=h for l,h in flash_windows)
    for code,mask in [("black",v["dark"][ix]>.985),("white",v["bright"][ix]>.985)]:
        for lo,hi in runs(mask,math.ceil(.04*fps)):
            expected=(code=="white" and flashed(lo,hi) and hi-lo<len(y)*.9)
            if code=="black" and kind=="finish" and hi==len(y):
                ramp=y[max(0,lo-fps//4):lo]
                expected=(len(ramp)>=4 and ramp[0]-ramp[-1]>35 and np.mean(np.diff(ramp)<=1)>.9
                          and hi-lo<=fps*.3)
            ambiguous=code=="white" and (kind=="pov" or flashed(lo,hi))
            level="context" if expected else ("error" if hi-lo>=fps*.3 and not ambiguous else "review")
            flag(code,start+lo,start+hi,level)
    for lo,hi in runs(v["panel"][ix],math.ceil(.10*fps)):
        flag("panel",start+lo,start+hi,"review" if kind in ("pov","unknown") else "error")
    # A persistent wide text strip is a review lead, not a proven spectator UI.
    if "echo" in v and kind=="pov":
        echo=v["echo"][detail]
        moving=v["mad"][at]>.45
        for j in range(0,len(at)-11,6):
            if np.count_nonzero((echo[j:j+12]>.22)&moving[j:j+12])>=9:
                flag("edge_echo",at[j],min(end,at[j+11]+fps//24))
                break
    tiles=v["hud"][detail]
    for j in range(0,len(tiles)-11,6):
        fixed=tiles[j:j+12].sum(axis=0)>=10
        if np.any((fixed.sum(axis=1)>=6)&fixed[:,:4].any(axis=1)&fixed[:,8:].any(axis=1)):
            flag("hud",at[j],min(end,at[j+11]+fps//24))
            break
    for lo,hi in runs(still,math.ceil(.28*fps)):
        if (y[lo:hi]>224).all() or (y[lo:hi]<22).all():
            continue
        # A quiet POV can still show a small moving opponent. Low motion is not a freeze.
        exact=max((b-a for a,b in runs(mad[lo:hi]==0)),default=0)
        if exact>=fps*.25:
            flag("freeze",start+lo,start+hi+1,"error" if exact>=fps*.75 else "review")
        else:
            flag("hold",start+lo,start+hi+1,"context" if hi-lo<fps*.9 else "review")
    for j in np.flatnonzero(mad>28):
        level="context" if flashed(j,j+2) else "review"
        flag("jump",start+j,start+j+2,level)
    if len(q):
        # A central drop must persist and agree with gradient. Ignore short pans.
        weak=(q<max(18.,.12*np.percentile(q,85)))&(g<1.65)
        for lo,hi in runs(weak,5):
            t0,t1=int(at[lo]),min(end,int(at[hi-1])+fps//24)
            if np.mean((v["luma"][t0:t1]<26)|(v["luma"][t0:t1]>222))>.6:
                continue
            moving=median(v["mad"][t0:t1])>4
            flag("soft",t0,t1,"context" if flash or moving else "review")
    for key,mask in [("under",y<38),("over",y>211)]:
        for lo,hi in runs(mask,math.ceil(.30*fps)):
            if (key=="under" and np.mean(v["dark"][ix][lo:hi])>.95 or
                    key=="over" and np.mean(v["bright"][ix][lo:hi])>.95):
                continue
            flag(key,start+lo,start+hi,"context" if key=="over" and flashed(lo,hi) else "review")
    # Only windows fully inside the clip can attribute a sound fault to this cut.
    first=(start*100+fps-1)//fps
    last=min(end*100//fps,len(a["rms"]))
    audio=slice(first,last)
    rms=a["rms"][audio]
    if not len(rms):
        if end-start>=fps*.03:
            flag("missing_audio",start,end,"error")
    else:
        for issue,mask,minlen in [("silent",rms<1.e-5,35),
                                   ("hiss",(a["high_band"][audio]>.8)&(rms>.01),15),
                                   ("clip",a["clipped"][audio]>=8,1),
                                   ("click",(a["step"][audio]>1.7)&(rms<.18),1)]:
            for lo,hi in runs(mask,minlen):
                flag(issue,(first+lo)*fps//100,math.ceil((first+hi)*fps/100))
        if max(rms)==0 and not any(x["code"]=="silent" for x in flags):
            flag("silent",start,end)
    diff=m["samples"]/m["audio_rate"]-m["total"]/fps
    if abs(diff)>.15:
        flag("length",start,end,"error")
    elif diff<-.025 and end/fps>m["samples"]/m["audio_rate"]+.025:
        flag("short",start,end)
    if m["audio"]["peak"].max()==0:
        flag("empty",start,end,"error")
    return dict(start=start,end=end,kind=kind,status=status(flags),issues=flags,
                measurements=dict(luma=median(y),sharp=median(q),gradient=median(g),chroma=median(ch),
                                  high_band=median(a["high_band"][audio]),
                                  detail_samples=len(q),peak_db=db(a["peak"][audio].max()) if len(rms) else None,
                                  rms_db=db(np.sqrt(np.mean(rms*rms))) if len(rms) else None,
                                  max_change=round(float(mad.max()),3) if len(mad) else 0,
                                  panel_frames=int(v["panel"][ix].sum())))


def compare_look(clips):
    # A scene change alone is not evidence of an incorrect grade.
    groups={}
    for group in ("pov","third"):
        rows=[r["measurements"] for r in clips if (r["kind"]=="pov")== (group=="pov")
              and r["kind"] not in ("flash_low","blinded") and r.get("measurements")]
        groups[group]={k:median([m[k] for m in rows if m[k] is not None])
                       for k in ("luma","chroma","sharp","gradient")}
        groups[group]["count"]=len(rows)
    a,b=groups.values()
    notices=[]
    if min(a["count"],b["count"])>=2:
        if abs(a["luma"]-b["luma"])>=50:
            notices.append("亮度")
        if abs(a["chroma"]-b["chroma"])>=12:
            notices.append("色度")
        if min(a["gradient"] or 0,b["gradient"] or 0)*2.5<max(a["gradient"] or 0,b["gradient"] or 0):
            notices.append("细节")
    return dict(groups=groups,review=notices)


def alternatives(plan,local,used):
    import storyboard
    ids={s["id"]:s for s in plan["shots"]}
    ids.update({t["id"]:t for t in plan["takes"]})
    for d in sorted((local/"takes").iterdir()):
        if not re.fullmatch("[ST][0-9]{2,4}-CINE[a-f0-9]{12}",d.name):
            continue
        report=setup.checked(setup.checked(d)/"capture.json")
        if not report.is_file():
            continue
        item=storyboard.read(report)
        sid=item.get("selection")
        if (item.get("sha256")!=plan["sha256"] or sid not in ids or not d.name.startswith(sid+"-")):
            continue
        source=ids[sid]
        job=item["job"]
        if (job["begin"],job["end"])!=(source.get("in_tick",source.get("start_tick")),
                                        source.get("out_tick",source.get("end_tick"))+1):
            continue
        raw=setup.checked(setup.checked(d/"raw")/"take0000")
        if raw.is_dir() and raw.resolve() not in used:
            yield raw.resolve(),source["kind"],d.name


def source_list(plan,clips,local,history):
    groups=defaultdict(list)
    for i,c in enumerate(clips,1):
        groups[Path(c["path"]).resolve()].append((i,c))
    for folder,rows in groups.items():
        kinds={c["kind"] for _,c in rows}
        yield folder,rows,next(iter(kinds)) if len(kinds)==1 else "unknown",rows[0][1]["source"]
    if history:
        for folder,kind,name in alternatives(plan,local,groups):
            yield folder,[],kind,name


def flash_ranges(plan,c):
    if c["kind"]!="pov":
        return []
    windows=[]
    for event in plan.get("flashes",[]):
        for victim in event["victims"]:
            if victim["id"]==plan["player"]["id"]:
                t=(event["tick"]-c["origin"])/64
                windows.append((math.floor((t-.06)*c["fps"]),
                                math.ceil((t+victim["seconds"]+.06)*c["fps"])))
    return windows


def run(media,local,plan,timeline,history=False,scan=None):
    scan=scan or source_metrics.scan
    r=dict(schema="cs2-source-qc/1",round=plan["round"],sha256=plan["sha256"],
           storyboard=timeline.get("storyboard",{}).get("digest"),sources=[],clips=[])
    used=list(source_list(plan,timeline["clips"],local,history))
    for index,(folder,rows,kind,name) in enumerate(used,1):
        print("原片检查",index,"/",len(used),name,flush=True)
        src=dict(id=index,name=name,selected=bool(rows))
        r["sources"].append(src)
        try:
            m=scan(media,folder)
            full=evaluate(m,0,m["total"],kind)
            src.update(fps=m["fps"],frames=m["total"],audio_rate=m["audio_rate"],
                       delta_ms=round((m["samples"]/m["audio_rate"]-m["total"]/m["fps"])*1000,2),
                       full=full)
            picks=[]
            for j,c in rows:
                require(m["fps"]==c["fps"],"原片帧率与时间线不一致")
                item=evaluate(m,c["first"],c["first"]+c["count"],c["kind"],flash_ranges(plan,c))
                item.update(index=j,shot=c["shot"],source=index)
                picks.append(item)
            r["clips"].extend(picks)
        except (OSError,ValueError,IndexError,KeyError,StopIteration,sp.SubprocessError) as exc:
            src["error"]=str(exc)[:240]
            for j,c in rows:
                r["clips"].append(dict(index=j,shot=c["shot"],source=index,kind=c["kind"],
                                      start=c["first"],end=c["first"]+c["count"],status="error",
                                      issues=[dict(code="decode",severity="error",start=c["first"],
                                                   end=c["first"]+c["count"])]))
    r["clips"].sort(key=lambda x:x["index"])
    r["look"]=compare_look(r["clips"])
    r["status"]=status([a for c in r["clips"] for a in c["issues"]])
    if r["status"]=="pass" and r["look"]["review"]:
        r["status"]="review"
    require(len(r["clips"])==len(timeline["clips"])>0,"原片检查未覆盖全部片段")
    return r
