"""03-3-B. Paired, duration-normalized technical indications, never a creative verdict."""
from collections import Counter
import storyboard
from cutlist import require

WEIGHTS=dict(subject=25,motion=20,framing=15,event=15,quality=10,transition=10,audio=5)
AUDIO={"silent","hiss","clip","click","length","short","empty","missing_audio","origin","desync"}
LABEL=dict(subject="主体遮挡线索",motion="运动与局部异常",framing="保护部位出画或贴边",
           event="事件窗口异常",quality="画质与界面",transition="跨镜头衔接",audio="原声技术异常")
STATUS=dict(block_b="B 有硬性冲突",block_a="A 有硬性冲突",block_both="两侧均有硬性冲突",
            review="需复核",limited="可比证据不足",flat="可比项接近",risk_a="A 的提示较多",risk_b="B 的提示较多")
CODES=dict(panel="拆包面板遮挡",black="持续黑屏",white="持续白屏",freeze="冻结",pts="时间戳断裂",
           decode="解码失败",missing_audio="缺少原声",length="音轨长度异常",empty="空音轨",
           desync="已确认音画错位",wall="已确认穿模",camera="机位或对象冲突",lost="关键事件缺失",
           fps="输出帧率不符")


def measure(v,anchors,side):
    qc=v["qc"]
    start,n=v["first"],v["count"]
    require(qc["start"]==start and qc["end"]==start+n and n>0,"指标与入剪范围不符。")
    blocks=[]
    notes=[]
    if v["camera"]=="error":
        blocks.append("camera")
    elif v["camera"]!="match":
        notes.append(v["camera_note"])
    masks={k:set() for k in ("quality","audio","subject","motion")}
    uncertain=Counter()
    for e in qc["issues"]:
        if e["severity"]=="context":
            continue
        code=e["code"]
        if e["severity"]=="error":
            blocks.append(code)
        if code in ("hold","jump"):
            # The independent motion pass distinguishes turns and intentional holds.
            continue
        mask=masks["audio" if code in AUDIO else "quality"]
        mask.update(range(max(start,e["start"]),min(start+n,e["end"])))
    for e in v["events"]:
        require(start<=e["start"]<=e["last"]<start+n,"质检证据越界。")
        if e["level"]=="uncertain":
            uncertain[e["kind"]]+=1
            continue
        if e["level"]=="context":
            continue
        if e["level"]=="priority" or e["kind"]=="geometry":
            notes.append("复查原片帧 "+str(e["start"])+" · "+"/".join(e["reasons"]))
        if e["kind"]!="geometry":
            masks["subject" if e["kind"]=="occlusion" else "motion"].update(range(e["start"],e["last"]+1))
    scores={k:round(len(z)*100/n,2) for k,z in masks.items()}
    scores.update(transition=None,framing=None,event=None)
    # No score for unavailable zones. Tracked/interpolated frames are not visibility labels.
    coverage=v["coverage"]
    if not v["protected"] or any(coverage.get(z,{}).get("sample",0)<max(3,.5*sum(coverage.get(z,{}).values()))
                                  for z in v["protected"]) or uncertain["occlusion"]:
        scores["subject"]=None
    f=v["framing"]
    if f and f["total"]==n and f.get("unknown",0)<=n*.2:
        scores["framing"]=round(100*(f.get("outside",0)+f.get("edge",0))/(n-f.get("unknown",0)),2)
    if not v["motion"] or uncertain["motion"] or v["motion"].get("unknown",0)>.2*sum(v["motion"].values()):
        scores["motion"]=None
    if not qc.get("measurements",{}).get("detail_samples"):
        scores["quality"]=None
    if qc.get("measurements",{}).get("rms_db") is None:
        scores["audio"]=None
    windows=set()
    radius=round(.08*v["fps"])
    for e in anchors:
        raw=e["reference" if side==0 else "raw"]
        if not start<=raw<start+n:
            blocks.append("lost")
        else:
            windows.update(range(max(start,raw-radius),min(start+n,raw+radius+1)))
    if windows and scores["motion"] is not None and scores["quality"] is not None:
        scores["event"]=round(len(windows.intersection(masks["motion"]|masks["quality"]))*100/len(windows),2)
    if uncertain:
        notes.append("存在证据缺口，共 "+str(sum(uncertain.values()))+" 处")
    return dict(id=v["id"],risk=scores,blocked=sorted(set(blocks)),notes=list(dict.fromkeys(notes)),
                uncertain=dict(uncertain),event_frames=len(windows))


def assess(a,b):
    common=[k for k in WEIGHTS if a["risk"][k] is not None and b["risk"][k] is not None]
    weight=sum(WEIGHTS[k] for k in common)
    delta={k:round(b["risk"][k]-a["risk"][k],2) for k in common}
    index=round(sum(WEIGHTS[k]*v for k,v in delta.items())/weight,2) if weight>=60 else None
    if a["blocked"] or b["blocked"]:
        status="block_both" if a["blocked"] and b["blocked"] else "block_a" if a["blocked"] else "block_b"
        index=None
    elif index is None:
        status="limited"
    elif a["notes"] or b["notes"] or (min(delta.values())<-2 and max(delta.values())>2):
        status="review"
    elif abs(index)<2:
        status="flat"
    else:
        status="risk_b" if index>0 else "risk_a"
    return dict(status=status,common_weight=weight,delta=delta,index=index,results=[a,b])


def compare(r):
    require(r["schema"]=="cs2-versions/1" and r["offline_only"] and not r["applied"]
            and not r["record_authorized"] and r["output_fps"]==120,"未经验证的对比版本。")
    rows=[]
    for pair in r["pairs"]:
        a,b=pair["versions"]
        base=r["inventory"][pair["index"]-1]
        require(base["shot"]==pair["shot"] and a["source"]==base["source"]
                and b["source"] in base["alternatives"] and a["id"]!=b["id"],"配对版本重复或错误。")
        rows.append(assess(*(measure(v,pair["clock"]["events"],i) for i,v in enumerate((a,b)))))
    return dict(schema="cs2-technical-comparison/1",versions=storyboard.digest(r),weights=WEIGHTS,
                offline_only=True,record_authorized=False,applied=False,rows=rows,
                counts=dict(Counter(x["status"] for x in rows)),skipped=len(r["skipped"]))
