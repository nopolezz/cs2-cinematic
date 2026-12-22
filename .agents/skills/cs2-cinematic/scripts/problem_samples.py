"""Private, bounded review evidence. No recording, replacing, or deleting original assets."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import tempfile

import archive
import consistency
import problem_library as problems
import repair
import repair_policy
import storyboard as sb
from demo_index import need


LINKS={"damaged":"SRC-001","wrong_player":"SRC-001","missing_action":"EDIT-001",
       "obstruction":"CAM-002","wall":"CAM-002","ground":"CAM-003","close":"CAM-003",
       "small":"LOOK-001","framing":"LOOK-001","dark":"LOOK-001","bright":"LOOK-001",
       "focus":"LOOK-001","hold":"EDIT-003","pace":"PACE-002","audio":"SOUND-001"}


def review_cases(plan,board,review,motion,observations=None):
    repair.validate(plan,board,review,motion)
    signature=sb.digest(review)
    verified=repair_policy.verified(observations,review,signature)
    summary=dict(review=signature,unconfirmed=0,confirmed=[],normal=0)
    clips=review["clips"]
    for c in clips:
        notes=verified.get(c["index"],[])
        summary["unconfirmed"]+=sum(not any(n["first"]<=w["start"] and n["last"]>=w["last"]
                                          for n in notes) for w in c["queue"])
        for n in notes:
            issue=n["issue"]
            if issue in repair_policy.NORMAL:
                summary["normal"]+=1
                continue
            code=LINKS[issue]
            # One occurrence per shot and issue type, independent of take number or retries.
            key=sb.digest([plan["sha256"],plan.get("round_start",plan["round"]),plan["player"]["id"],
                           c["shot"],code])
            item=dict(key=key,selection=sb.digest([signature,n])[:20],rule=code,level="E2",
                      evidence=n["evidence"],issue=issue,index=c["index"],shot=c["shot"],
                      first=n["first"],last=n["last"],source=c["source"],fps=c["fps"],
                      kind="text" if issue in repair_policy.TECH else "clip" if issue in
                           {"pace","hold","audio","ground","close"} else "still")
            if item not in summary["confirmed"]:
                summary["confirmed"].append(item)
    return summary


def inspect_source(local,plan,board,review,motion,item):
    c=review["clips"][item["index"]-1]
    m=motion["clips"][item["index"]-1]
    sid,source=c["shot"],c["source"]
    need(re.fullmatch(r"[ST][0-9]{2,4}-CINE[a-f0-9]{12}",source),"暂不摘录无原生来源的旧素材。")
    folder=archive.plain(local/"takes"/source/"raw"/"take0000")
    shot=next(s for s in plan["shots"] if s["id"]==sid)
    choice=next(s for s in board["shots"] if s["id"]==sid)
    files=[folder/"video.mp4",folder/"audio.wav",folder.parents[1]/"capture.json"]
    before=[archive.stamp(p) for p in files]
    start=m["origin"]
    rate=c["fps"]
    origin=dict(c,path=str(folder),legacy=False,origin=start,lo=start+c["first"]*64/rate,
                hi=start+(c["first"]+c["count"])*64/rate)
    history=consistency.historical_jobs(local,{source})
    status,detail=consistency.source_evidence(plan,local,shot,choice,origin,None,history,{}, {})
    need(status=="match","原片来源不符。"+detail)
    count=sb.read(files[2])["usable_source_frames"]
    need(before==[archive.stamp(p) for p in files],"核对时原片发生变化。")
    return files,before,count


def window(item,count):
    a,b,fps=item["first"],item["last"],item["fps"]
    need(fps in (240,480) and 0<=a<=b<count,"反例帧范围无效。")
    center=(a+b)//2
    if item["kind"]=="still":
        return center,1
    length=min(count,max(3*fps,b-a+1))
    need(2*fps<=length<=5*fps,"源片太短或问题范围超过五秒，请重新定位片段。")
    return max(0,min(count-length,center-(length-1)//2)),length


def render(media,files,item,count,stage):
    """Native clock, one image or 2–5 s video. A clip keeps synchronous source sound."""
    start,length=window(item,count)
    fps=item["fps"]
    still=item["kind"]=="still"
    dest=stage/("example.png" if still else "example.mp4")
    base=[media/"ffmpeg.exe","-v","error","-nostdin","-xerror","-n"]
    seek=["-ss",f"{start/fps:.9f}","-protocol_whitelist","file","-i"]
    args=base+seek+[files[0]]
    if still:
        args+=["-map","0:v:0","-frames:v","1","-vf","scale=1280:-2","-an","-update","1"]
    else:
        args+=seek+[files[1],"-map","0:v:0","-map","1:a:0","-t",f"{length/fps:.9f}",
                    "-vf","fps=60,scale=960:-2","-c:v","libx264","-pix_fmt","yuv420p",
                    "-crf","19","-c:a","aac","-b:a","192k","-ar","48000"]
    subprocess.run(args+["-map_metadata","-1",dest],capture_output=True,check=True,timeout=120)
    info=json.loads(subprocess.check_output([media/"ffprobe.exe","-v","error","-show_streams",
                                              "-of","json",dest],timeout=30))
    streams=info["streams"]
    need([s["codec_type"] for s in streams]==(["video"] if still else ["video","audio"]),
         "摘录缺少音轨或画面。")
    if not still:
        need(all(abs(float(s["duration"])-length/fps)<.05 for s in streams),"反例长度或音画时长异常。")
    subprocess.run(base+["-i",dest,"-map","0","-f","null","-"],capture_output=True,check=True,timeout=40)
    return dict(file=dest.name,bytes=archive.stamp(dest)[2],sha256=archive.digest(dest),
                source_first=start,source_count=length)


def usage(folder):
    total=0
    if folder.is_dir():
        for p in folder.iterdir():
            archive.plain(p)
            total+=usage(p) if p.is_dir() else archive.stamp(p)[2]
    return total


def persist(store,media,item,files,before,count,signature):
    need(re.fullmatch("[0-9a-f]{64}",item["key"]) and item["kind"] in ("still","clip")
         and item["level"]=="E2","仅摘录复核过的有效原片。")
    root=problems.folder(store)
    base=archive.plain(root/"反面素材")
    base.mkdir(exist_ok=True,parents=True)
    destination=archive.plain(base/item["key"])
    lock=archive.plain(root/".saving")
    lock.touch(exist_ok=False)
    try:
        if destination.exists():
            saved=sb.read(archive.plain(destination/"case.json"))
            need(saved["case"]["key"]==item["key"] and saved["sample"]["file"] in
                 ("example.png","example.mp4"),"已有样例记录异常，未覆盖。")
            p=archive.plain(destination/saved["sample"]["file"])
            need(archive.stamp(p)[2]==saved["sample"]["bytes"] and
                 archive.digest(p)==saved["sample"]["sha256"],"已有样例已变动，未覆盖。")
            return dict(status="existing",folder=str(destination),selection=saved["case"]["selection"])
        used=usage(base)
        need(used<problems.LIMIT,"反面素材达到预算，未替换旧文件。")
        with tempfile.TemporaryDirectory(dir=root) as td:
            stage=Path(td)/"sample"
            stage.mkdir()
            need(before==[archive.stamp(p) for p in files],"原片已变动。")
            sample=render(media,files,item,count,stage)
            need(before==[archive.stamp(p) for p in files],"摘录时原片已变动。")
            doc=dict(schema="cs2-problem-sample/1",case=item,review=signature,sample=sample)
            (stage/"case.json").write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf8")
            need(used+usage(stage)<=problems.LIMIT,"摘录后将超出容量预算，旧文件保留。")
            stage.rename(destination)
        return dict(status="saved",folder=str(destination),selection=item["selection"])
    finally:
        lock.unlink()
