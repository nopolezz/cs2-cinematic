"""Check complete silent local decodes, actual render receipts and matched source samples."""
from fractions import Fraction
from pathlib import Path
import subprocess as sp

import numpy as np
import edit
import media_check as mc
import probes
import setup_env as setup
import source_metrics as metrics
import source_qc
import storyboard as sb
import trial_render
import trial_plan
from cutlist import require,FPS


def measurements(v,start,end,kind):
    ix=(v["frame"]>=start)&(v["frame"]<end)
    require(ix.any(),"目标镜头没有采样依据。")
    z={k:round(float(np.median(v[k][ix])),3) for k in ("sharp","gradient","chroma")}
    z.update(luma=round(float(np.median(v["luma"][start:end])),3),samples=int(ix.sum()))
    flags=[]
    for label,mask,n in (("黑屏",v["dark"][start:end]>.985,36),
                         ("白屏",v["bright"][start:end]>.985,36),
                         ("面板",v["panel"][start:end],12),
                         ("冻结",v["mad"][start+1:end]==0,90)):
        for a,b in source_qc.runs(mask,n):
            if label=="白屏" and kind in ("flash_low","blinded","pov"):
                continue
            flags.append(dict(kind=label,start=start+a,last=start+b-1+int(label=="冻结")))
    return dict(**z,flags=flags)


def relative(a,b):
    why=[]
    if a["gradient"]>1 and b["gradient"]<.55*a["gradient"] and b["sharp"]<.4*a["sharp"]:
        why.append("中心细节与边缘强度同时大幅下降")
    if abs(a["luma"]-b["luma"])>=45:
        why.append("镜头亮度差异大")
    if abs(a["chroma"]-b["chroma"])>=12:
        why.append("色度变化大")
    return why


def receipts(tl,area,data):
    result=dict(finished=0,motion=0,effective=0,sampled=0)
    warnings=[]
    for i,z in zip(area["indices"],data,strict=True):
        c=tl["clips"][i]
        require(z["index"]==i+1 and z["clip"]==sb.digest(c),"精修凭据不属于本镜头。")
        trial_render.check_receipt(c,z)
        lo=max(0,area["start"]-c["a"])
        hi=min(c["n"],area["end"]-c["a"])
        result["finished"]+=hi-lo
        result["motion"]+=sum(lo<=n<hi for n,_,_ in z["motion"])
        result["effective"]+=sum(lo<=x["n"]<hi and x.get("changed",0)>0 for x in z["probes"])
        result["sampled"]+=sum(lo<=x["n"]<hi for x in z["probes"])
        if max(x["lens_delta"] for x in z["probes"])<.02:
            warnings.append(c["shot"]+" 精修抽样几乎无变化")
    require(result["finished"]==area["frames"],"预览未完整覆盖精修区域。")
    if result["motion"]>result["effective"]:
        warnings.append("部分方向模糊帧在抽样亮度中未测到变化")
    return result,warnings


def check(media,folder,label,tl,item):
    area=item["area"]
    movie=folder/(label+".mp4")
    data=sb.read(folder/(label+".json"))
    n=area["frames"]
    require(mc.file_digest(movie)==data["sha256"] and data["frames"]==n,"试片与渲染记录不匹配。")
    stream,=edit.info(media,movie)
    require([stream["width"],stream["height"]]==[1920,1080] and stream["codec_type"]=="video"
            and Fraction(stream["avg_frame_rate"])==Fraction(stream["r_frame_rate"])==FPS
            and int(stream["nb_frames"])==n and not metrics.packet_clock(media,movie,stream),"试片规格或帧间隔异常。")
    counts,warnings=receipts(tl,area,data["receipts"])
    c=tl["clips"][item["index"]-1]
    start=c["a"]-area["start"]
    end=start+c["n"]
    v=metrics.video(media,movie,FPS,n)
    score=measurements(v,start,end,c["kind"])
    # Check the replacement and both sides of its cuts, including action frames.
    targets={start,(start+end)//2,end-1,*[start+m for m in c["moments"].values()]}
    if start:
        targets.add(start-1)
    if end<n:
        targets.add(end)
    raw=mc.frames(media,movie,FPS,targets)
    checks=[]
    for i in area["indices"]:
        part=tl["clips"][i]
        mapping={}
        for pos in sorted(targets):
            f=pos+area["start"]-part["a"]
            if 0<=f<part["n"]:
                mapping[pos]=part["first"]+int(sum(part["edges"][f:f+2])*.5)
        if not mapping:
            continue
        refs=mc.frames(media,Path(part["path"])/"video.mp4",part["fps"],mapping.values())
        for pos,at in mapping.items():
            frame=area["start"]+pos
            layers=[o["kind"] for o in tl["overlays"] if o["start"]<=frame<o["start"]+o["n"]]
            value=mc.similarity(refs[at],raw[pos],layers)
            fade=frame>=tl["frames"]-min(30,tl["clips"][-1]["n"]//4)
            checks.append(dict(frame=frame,raw=at,similarity=value,fade=fade,layers=layers))
            if value<.70 and not fade:
                warnings.append(f"第 {frame} 帧与原片相关性偏低")
    require(len(checks)==len(targets),"目标帧或切点漏检。")
    thumb=folder/(label+".jpg")
    sp.run([media/"ffmpeg.exe","-nostdin","-v","error","-xerror","-y","-ss",str((start+end)//2/FPS),
            "-i",movie,"-an","-vf","scale=960:540:flags=area","-frames:v","1","-q:v","2","-update","1",thumb],
           check=True,timeout=60)
    return dict(file=movie.name,sha256=data["sha256"],counts=counts,measurements=score,checks=checks,
                warnings=warnings),raw


def finish(dest):
    import trial_view
    local=setup.owned(setup.ROOT)
    media,_,reason=probes.media(setup.settings(local),setup.ROOT)
    require(media,reason)
    report=sb.read(dest/"trial.json")
    base=sb.read(dest/"baseline.json")
    require(sb.digest(base)==report["baseline"],"原时间线已变化。")
    for k,item in enumerate(report["pairs"],1):
        folder=dest/f"pair-{k:02}"
        new=sb.read(folder/"candidate.json")
        require(item["folder"]==folder.name and sb.digest(new)==item["timeline"]
                and item["area"]==trial_plan.area(base,item["index"]-1),"试验窗口或候选版本已变化。")
        if not report["preview"]:
            continue
        a,xa=check(media,folder,"A",base,item)
        b,xb=check(media,folder,"B",new,item)
        why=relative(a["measurements"],b["measurements"])
        c=base["clips"][item["index"]-1]
        boundary={str(i+item["area"]["start"]):round(float(np.mean(np.abs(
            xa[i].astype(float)-xb[i]))),3) for i in xa if not c["a"]<=i+item["area"]["start"]<c["b"]}
        if any(v>3 for v in boundary.values()):
            why.append("非替换区域切点样本差异较大")
        why.extend(a["warnings"]+b["warnings"])
        why.extend(x["kind"]+"线索" for x in b["measurements"]["flags"])
        item.update(a=a,b=b,warnings=why,edges_delta=boundary)
        if why and item["status"]=="trial":
            item["status"]="review"
    edit.save(dest/"quality.json",report)
    setup.commit(dest/"index.html",trial_view.page(report))
    print("局部试验报告",dest/"index.html",flush=True)
    return report
