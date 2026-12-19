"""E4-A. Recalculate only the candidate clock. Keep all selected neighbouring cuts fixed."""
from copy import deepcopy
from pathlib import Path
import projection
import sequence
import storyboard as sb
import shot_sanity
from cutlist import require,RATE,FPS


def area(tl,index):
    clips=tl["clips"]
    c=clips[index]
    lo=max(0,c["a"]-FPS)
    hi=min(tl["frames"],c["b"]+FPS)
    # If a cut crosses a continuous engagement, include the complete action.
    for block in sequence.sections(clips):
        if sequence.family(block[0])=="combat" and block[0]["a"]<hi and block[-1]["b"]>lo:
            lo=min(lo,block[0]["a"])
            hi=max(hi,block[-1]["b"])
    parts=[i for i,x in enumerate(clips) if x["a"]<hi and x["b"]>lo]
    return dict(start=lo,end=hi,frames=hi-lo,indices=parts,
                layers=[o for o in tl["overlays"] if o["start"]<hi and o["start"]+o["n"]>lo])


def revised(c,clips,index,version,local,rhythm):
    src=version["source"]
    x=dict(c,source=src,legacy=False,path=str((local/"takes"/src/"raw"/"take0000").resolve()))
    x.update({k:version[k] for k in ("first","count","origin","fps")})
    x["lo"]=x["origin"]+x["first"]*RATE/x["fps"]
    x["hi"]=x["origin"]+(x["first"]+x["count"])*RATE/x["fps"]
    block=next(g for g in sequence.sections(clips) if any(item is clips[index] for item in g))
    j=block.index(clips[index])
    context=(sum(z["count"]/z["fps"] for z in block[:j]),sum(z["count"]/z["fps"] for z in block),
             len(block),block[j-1]["kind"] if j else None)
    x["edges"],x["rhythm"]=rhythm.curve(x,x["first"],x["count"],x["lo"],x["kind"],x["hits"],context)
    return x


def validate(base,new,index,expected):
    # Blacklist no parameters: everything is immutable except these measured fields.
    def fixed(obj,allowed):
        return {k:v for k,v in obj.items() if k not in allowed}
    require(base["fps"]==FPS and base["finish"]=="opencl-1" and base["quality_profile"]=="cinematic-v3"
            and fixed(new,{"clips","rhythm"})==fixed(base,{"clips","rhythm"}),"总帧、事件、包装或输出配置漂移。")
    require(len(base["clips"])==len(new["clips"]) and 0<=index<len(new["clips"]),"片段数量变化。")
    allowed={"path","source","legacy","origin","first","lo","hi","edges","rhythm"}
    for i,(a,b) in enumerate(zip(base["clips"],new["clips"])):
        if i!=index:
            require(a==b,"非目标片段发生变化 "+a["shot"])
            continue
        require(fixed(a,allowed)==fixed(b,allowed) and b==expected,"替换参数超出预期或使用了错误候选。")
        require(len(b["edges"])==b["n"]+1,"重新变速后无法保持切点。")
        require(max(abs(a[k]-b[k]) for k in ("lo","hi"))<=RATE/(2*b["fps"])+.00001,
                "候选时间偏差超过半个原片帧。")
        projection.check_clock(b,a["a"])
        require(a["rhythm"]["events"]==b["rhythm"]["events"],"原有事件锚点增减。")
        require(all(projection.frame_for_tick(a,t)==projection.frame_for_tick(b,t)
                    for _,t in a["rhythm"]["events"]),"关键动作落帧变化。")
    require(fixed(base["rhythm"],{"cuts","motion_frames","fast_frames","slow_frames"})==
            fixed(new["rhythm"],{"cuts","motion_frames","fast_frames","slow_frames"}),"节奏或声音策略变化。")
    require(new["rhythm"]["cuts"]==sequence.review(new["clips"])
            and new["rhythm"]["motion_frames"]==sum(len(x["rhythm"]["vectors"]) for x in new["clips"])
            and all(new["rhythm"][k]==sum(x["rhythm"][k] for x in new["clips"]) for k in ("fast_frames","slow_frames")),
            "节奏统计与新时间线不一致。")
    require([[x["a"] for x in g] for g in sequence.sections(base["clips"])]==
            [[x["a"] for x in g] for g in sequence.sections(new["clips"])],"跨镜头动作组变化。")


def build(plan,board,base,pair,local,rhythm,decision):
    i=pair["index"]-1
    a=base["clips"][i]
    v=pair["versions"][1]
    require(a["fps"]==v["fps"] and a["count"]==v["count"],"原片帧率或采样长度变化。")
    candidate=deepcopy(base)
    x=revised(a,base["clips"],i,v,local,rhythm)
    candidate["clips"][i]=x
    candidate["rhythm"]=rhythm.summary(candidate["clips"])
    validate(base,candidate,i,x)
    result=shot_sanity.build(plan,board,candidate,local)
    check=next(z for z in decision["tests"] if z["id"]==v["id"])
    reasons=[e["message"] for e in result["issues"] if e["level"]!="info"]
    status="blocked" if result["status"]=="error" or check["blocked"] else "review"
    if status!="blocked" and not reasons and decision["action"]=="propose" and decision["candidate"]==v["source"]:
        status="trial"
    return candidate,dict(index=i+1,shot=a["shot"],source=v["source"],area=area(base,i),
        timeline=sb.digest(candidate),status=status,action=decision["action"],why=check["why"],notes=reasons,
        blocked=check["blocked"],speed_changed=x["edges"]!=a["edges"],
        guards_changed=x["rhythm"]["guards"]!=a["rhythm"]["guards"],
        edge_ms=pair["clock"]["edge_ms"],kills=base["kills"],shutter=x["post"].get("shutter",270))
