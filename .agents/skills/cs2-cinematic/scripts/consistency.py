"""01-D. Compare a freshly resolved local edit with captured jobs and delivery evidence."""
from __future__ import annotations
from bisect import bisect_right
from itertools import groupby, zip_longest
from pathlib import Path
import json
import subprocess
import re

import camera_motion as cm
import finish
import post
import storyboard as sb
from cutlist import require


def normalized(obj):
    # Normalize integer tick keys exactly as the saved JSON will.
    return json.loads(json.dumps(obj,allow_nan=False))


def issue(r, area, message, shot="", severity="error"):
    r["issues"].append(dict(area=area,shot=shot,severity=severity,message=message))


def check_fields(r, area, ref, actual, keys, sid=""):
    changed=[k for k in keys if (k in ref)!=(k in actual) or ref.get(k)!=actual.get(k)]
    if changed:
        issue(r,area,"与本版不符 · "+" / ".join(changed),sid)


def chosen_jobs(plan,board,batch_report):
    if batch_report is None:
        return {}
    import batch
    jobs=batch_report["jobs"]
    label=dict(version=board["version"],digest=board["digest"])
    require(batch_report.get("schema")=="cs2-batch/1" and batch_report.get("storyboard")==label
            and batch_report["sha256"]==plan["sha256"] and batch_report["round"]==plan["round"]
            and batch_report["signature"]==sb.digest([batch.signature(plan,jobs),board["digest"]]),
            "批次、任务或分镜摘要不一致。")
    selected={}
    for j in jobs:
        for sid in j["shots"]:
            require(sid not in selected,"批次含重复镜号。")
            selected[sid]=j
    return selected


def camera_status(plan,shot,choice,record,job=None):
    if record is None:
        return "unknown","缺少实录机位记录"
    sid=shot["id"]
    actual=record["job"]
    sel=record["selection"]
    if (record["sha256"]!=plan["sha256"] or sel not in (sid,shot["source"])
            or actual["name"]!=plan["player"]["name"].strip().lower()
            or actual.get("steam") and actual["steam"]!=plan["player"]["id"]):
        return "error","录制来源或选手身份有误"
    if job and (sel!=job["id"] or actual!=job["job"]):
        return "error","实录任务与指定批次不一致"
    keys=actual["keys"]
    if shot["kind"]=="pov":
        if keys or shot["target"]!=plan["player"]["id"]:
            return "error","第一人称或观察对象不符"
        return ("match","第一人称选手编号一致") if actual.get("steam") else ("unknown","仅有选手名，缺少选手编号")
    if not keys:
        return "error","第三人称缺少机位关键帧"
    spec=choice.get("camera",{})
    cfg=cm.settings(shot,spec or dict(move=cm.DEFAULTS.get(shot["kind"])),plan["sha256"])
    if cfg["move"]=="locked":
        return ("match","锁定关键帧一致") if keys==cfg["keys"] else ("error","已锁定的机位发生改变")
    rows=cm.d.track(shot,shot["target"])
    for opt in cm.variants(cfg,spec,choice["allow"]):
        if keys==cm.trajectory(shot,rows,opt):
            return "match","机位符合指定批次" if job else "机位在分镜允许范围内"
    return "different","录制轨迹与本版候选不同 · "+cfg["label"]


def record_for(local,c):
    if c["legacy"]:
        return None
    import setup_env as setup
    require(re.fullmatch("[ST][0-9]{2,4}-CINE[a-f0-9]{12}",c["source"]),"素材编号无效。")
    # Only follow the trusted collector's local directory. Never follow paths from an audit target.
    report=setup.checked(setup.checked(local/"takes"/c["source"])/"capture.json")
    return sb.read(report) if report.is_file() else None


def take_name(local,c):
    """Only a real collector directory can promote a library mapping to a recording."""
    path=Path(c["path"])
    name=path.parents[1].name if len(path.parents)>=2 else ""
    if (not re.fullmatch("[ST][0-9]{2,4}-CINE[a-f0-9]{12}",name)
            or path!=local/"takes"/name/"raw"/"take0000"):
        return None
    return name


def historical_jobs(local,names):
    """Read the batch index once. Job IDs can be reused; join on result folder only."""
    import config_guard as guard
    if not names:
        return {}
    root=guard.plain(local,"batches")
    if not root.is_dir():
        return {}
    found={}
    for folder in sorted(root.iterdir()):
        if not re.fullmatch("[a-f0-9]{16}",folder.name):
            continue
        try:
            file=guard.plain(root,folder.name,"batch.json")
            if not file.is_file():
                continue
            report=sb.read(file)
            if not report.get("live"):
                continue
            for job in report["jobs"]:
                name=(job.get("result") or {}).get("folder")
                if name in names:
                    found.setdefault(name,[]).append((folder.name,report,job))
        except (OSError,ValueError,KeyError,AttributeError,TypeError):
            # Unrelated partial reports cannot substitute for a capture record.
            continue
    return found


def check_history(plan,report):
    """An old signature verifies only that recording, never the current storyboard."""
    import batch
    signature=batch.signature(plan,report["jobs"])
    label=report.get("storyboard")
    if label is not None:
        require(type(label["version"]) is int and label["version"]>0 and
                re.fullmatch("[a-f0-9]{64}",label["digest"]),"历史批次分镜标识无效。")
        signature=sb.digest([signature,label["digest"]])
    require(report["schema"]=="cs2-batch/1" and report["live"] is True
            and report["round"]==plan["round"] and report["sha256"]==plan["sha256"]
            and report["signature"]==signature,"历史批次与当前 Demo、回合或任务摘要不符。")


def probe_unbatched(local,path,rec):
    # A library mapping does not itself prove a clip's metadata. Match the
    # collector's probe to capture.json when there is no signed batch result.
    import edit, probes, setup_env
    media=next((m for m in probes.media_candidates(setup_env.settings(local),setup_env.ROOT)
                if (m/"ffprobe.exe").is_file()),None)
    require(media is not None,"缺少 FFprobe，无法核验独立原片。")
    actual=edit.probe_source(media,path)
    require((actual["fps"],actual["usable"])==(rec["source"]["fps"],rec["source"]["frames"]),
            "原片帧率或帧数与实录记录不符。")


def source_evidence(plan,local,s,choice,c,job,history,cache,origin):
    import batch, config_guard as guard
    name=take_name(local,c)
    if not name:
        if c["legacy"] and job is None:
            return "unknown","旧库路径未指向本地采集目录，无法核实来源"
        return "error","素材路径与本地采集目录不符"
    origin["take"]=name
    require(c["source"]==("raw" if c["legacy"] else name),"素材编号与原片路径不一致。")
    folder=guard.plain(local,"takes",name)
    path=guard.plain(folder,"raw","take0000")
    for filename in ("video.mp4","audio.wav"):
        file=guard.plain(path,filename)
        require(file.is_file() and file.stat().st_size>0,"缺少原片或原声。")
    rec=record_for(local,dict(legacy=False,source=name))
    if rec is None:
        require(job is None and name not in history,"批次对应的实录记录缺失。")
        return "unknown","缺少实录记录，无法核实来源"
    actual=rec["job"]
    sel=rec["selection"]
    state,detail=camera_status(plan,s,choice,rec,job)
    if state not in ("match","unknown"):
        return state,detail
    require(name.startswith(sel+"-") and actual["rate"]==plan["tick_rate"]==64
            and actual["fps"]==rec["source"]["fps"]==c["fps"]==s["fps"] in (240,480)
            and rec["source"]["size"]==[1920,1080],"实录编号或原片规格不一致。")
    config=rec["config"]
    require(all(config[k] is True for k in ("exact","restored","launch_match"))
            and config["pending"] is False,"实录未通过配置恢复核验。")
    if c["legacy"]:
        require(s["in_tick"]-.5<=c["lo"]<c["hi"]<=s["out_tick"]+1.5,
                "旧库入剪窗口超出分镜范围。")
    else:
        take=next(v for v in plan["takes"] if v["id"]==s["source"])
        bounds=(s["in_tick"],s["out_tick"]+1) if sel==s["id"] else (take["start_tick"],take["end_tick"]+1)
        require((actual["begin"],actual["end"])==bounds,"录制窗口与计划不一致。")
    events=rec["events"]
    tags=["LOADED","SEEK"]+(["CAM","VIEW"] if actual["keys"] else ["POV"])+["START","STOP","EXIT"]
    require([e.split()[0] for e in events]==tags,"缺少完整的实录机位和起止记录。")
    start,stop=(int(e.split()[1]) for e in events[-3:-1])
    first,last=c["first"],c["first"]+c["count"]
    rate=c["fps"]
    require(start==c["origin"] and 0<=start-actual["begin"]<=4
            and 0<=stop-actual["end"]<=4 and 0<=first<last<=rec["usable_source_frames"]
            and abs(rec["source"]["frames"]/rate-(actual["end"]-actual["begin"])/64)<=.1
            and rec["source"]["frames"]-1<=rec["usable_source_frames"]<=rec["source"]["frames"]
            and abs(c["lo"]-(start+first*64/rate))<.001
            and abs(c["hi"]-(start+last*64/rate))<.001
            and c["hi"]<=stop+.5,"实录起点、原片范围或入剪时钟不符。")
    bindings=history.get(name,[]) if job is None else []
    if job is not None and (job.get("state")=="done" or "result" in job):
        bindings=[(None,None,job)]
    if bindings:
        for batch_id,report,entry in bindings:
            if report is not None:
                check_history(plan,report)
            require(entry["state"]=="done" and entry["id"]==sel and entry["job"]==actual
                    and s["id"] in entry["shots"] and entry["result"]["folder"]==name,
                    "批次镜号、任务或实录目录与当前原片不符。")
            if cache.get(name) is None:
                cache[name]=batch.verify_result(folder,entry,plan["sha256"])
            require(cache[name]==entry["result"],"实录记录、预览或原始音画摘要与批次不符。")
            if report is not None:
                origin.update(batch=batch_id,version=(report.get("storyboard") or {}).get("version"))
        origin["kind"]="historical" if job is None else "specified"
    else:
        if name not in cache:
            probe_unbatched(local,path,rec)
            cache[name]=None
        origin["kind"]="library" if c["legacy"] else "capture"
    if not actual.get("steam") and len(plan["player"]["id"])==17:
        return "unknown","仅有选手名，缺少选手编号"
    return state,detail


def preflight(plan,board,expected,local,batch_report=None):
    shots=post.decisions(plan,board)
    selected=[s for s in shots if s["edit_choice"]["level"]!="optional"]
    r=dict(schema="cs2-conformance/1",round=plan["round"],version=board["version"],
           digest=board["digest"],phase="timeline",issues=[],shots=[],frames=expected["frames"],
           segments=len(expected["clips"]),kills=len(plan["kills"]),overlays=len(expected["overlays"]))
    clips=expected["clips"]
    post.bind([dict(c) for c in clips],shots)
    if (expected["storyboard"]["digest"]!=board["digest"] or expected["sha256"]!=plan["sha256"]
            or expected["round"]!=plan["round"] or expected["fps"]!=120 or expected["finish"]!="opencl-1"
            or expected["rhythm"]["audio"]!="native-pcm" or expected["quality_profile"]!="cinematic-v3"):
        issue(r,"分镜","工程、版本或输出规格不符")
    cursor=0
    kills={}
    for c in clips:
        e=c["edges"]
        if (c["a"]!=cursor or c["b"]!=cursor+c["n"] or len(e)!=c["n"]+1
                or e[0]!=0 or e[-1]!=c["count"] or any(not 0.99999<=b-a<14 for a,b in zip(e,e[1:]))):
            issue(r,"切点","时间线断开或采样范围异常",c["shot"])
        cursor=c["b"]
        for k in c["hits"]:
            n=bisect_right(e,(k-c["lo"])*c["fps"]/64)-1
            if not 0<=n<c["n"] or n!=c["moments"].get(str(k)):
                issue(r,"击杀","事件与采样曲线不符",c["shot"])
            kills[str(k)]=c["a"]+n
    if cursor!=r["frames"] or kills!=normalized(expected["kills"]) or list(kills)!=[str(k["tick"]) for k in plan["kills"]]:
        issue(r,"击杀","总帧数或击杀帧表不符")
    jobs=chosen_jobs(plan,board,batch_report)
    history=historical_jobs(local,{name for c in clips if c["shot"] not in jobs
                                   and (name:=take_name(local,c))})
    cache={}
    if [sid for sid,_ in groupby(c["shot"] for c in clips)]!=[s["id"] for s in selected]:
        issue(r,"分镜","入剪顺序与本版不符")
    for s in selected:
        sid=s["id"]
        choice=s["edit_choice"]
        group=[c for c in clips if c["shot"]==sid]
        params=choice.get("post",{})
        for c in group:
            if c["kind"]!=s["kind"] or c["post"]!=params:
                issue(r,"分镜","镜头类型或后期参数偏离",sid)
            if "focus" in params and c["focus"]!=finish.settings(s["kind"],params["focus"],post=params):
                issue(r,"精修","实际焦区与分镜不符",sid)
        origins=[]
        states=[]
        job=jobs.get(sid)
        for c in group:
            origin=dict(kind="unknown",legacy=c["legacy"],first=c["first"],count=c["count"])
            try:
                if job and batch_report.get("live"):
                    require(job.get("state")=="done" and job.get("result"),
                            "指定实录批次未完成该镜头。")
                state,detail=source_evidence(plan,local,s,choice,c,job,history,cache,origin)
                if origin["kind"]=="specified":
                    origin.update(version=board["version"],signature=batch_report["signature"])
            except (OSError,ValueError,KeyError,TypeError,AttributeError,StopIteration,
                    IndexError,subprocess.SubprocessError) as exc:
                state,detail="error","实录来源核验失败 · "+(str(exc)[:180] or type(exc).__name__)
            if state!="match":
                issue(r,"机位",detail,sid,"review" if state=="unknown" else "error")
            origin["status"]=state
            origins.append(origin)
            states.append((state,detail))
        state,detail=max(states,key=lambda p:{"match":0,"unknown":1,"different":2,"error":3}[p[0]])
        r["shots"].append(dict(id=sid,kind=s["kind"],action=choice["action"],start=group[0]["a"],
                               end=group[-1]["b"],segments=len(group),camera=state,detail=detail,
                               sources=origins))
    # Resolve explicit cues again on the final timeline, including after --match.
    if post.overlays(board,clips,expected["overlays"],cursor)!=expected["overlays"]:
        issue(r,"包装","卡面或字效的入场时间和分镜不符")
    for field,value in board["graphics"].get("design",{}).items():
        key={"color":"card_color","card_style":"card_style","asset":"card_asset_sha256"}.get(field)
        if key and expected.get(key)!=value:
            issue(r,"包装",field+" 与分镜不符")
    return r


def compare_timeline(r,expected,actual):
    expected=normalized(expected)
    if "storyboard" in actual:
        check_fields(r,"分镜",expected,actual,["storyboard"])
    else:
        issue(r,"分镜","旧时间线未绑定分镜版本，按现有素材回溯核对",severity="review")
    check_fields(r,"工程",expected,actual,["schema","round","sha256","frames","seconds","fps","shutter","finish","quality_profile"])
    check_fields(r,"击杀",expected,actual,["kills"])
    check_fields(r,"节奏",expected,actual,["rhythm"])
    check_fields(r,"包装",expected,actual,["overlays","card_asset_sha256","card_color","card_style",
                                           "style_name","clutch_beats","card_phases"])
    for i,(a,b) in enumerate(zip_longest(expected["clips"],actual["clips"]),1):
        label=f"片段 {i} · "+(a or b)["shot"]
        if a is None or b is None:
            issue(r,"分镜","片段多出或缺失",label)
            continue
        check_fields(r,"分镜",a,b,["shot","kind","source","path","legacy"],label)
        check_fields(r,"切点",a,b,["a","b","n","fps","first","count","origin","lo","hi"],label)
        check_fields(r,"击杀",a,b,["hits","moments"],label)
        check_fields(r,"节奏",a,b,["sequence","edges","rhythm"],label)
        check_fields(r,"精修",a,b,["focus"],label)
        if "storyboard" in actual or "post" in b:
            check_fields(r,"后期",a,b,["post","shot_clock"],label)
        elif any(a["post"].get(k,default)!=default for k,default in
                 (("gain_db",0),("fade_ms",0),("motion",1),("shutter",270),
                  ("replay_audio",None),("tail_audio",None),("flight",None),("ambience",None))):
            issue(r,"后期","旧版缺少本次非默认参数",label)


def check_qc(r,expected,qc):
    ref=normalized(expected)
    ref.update(cfr=120,size=[1920,1080],audio_rate=48000,decode="pass",clips=len(ref["clips"]))
    check_fields(r,"输出",ref,qc,["frames","cfr","size","audio_rate","decode","clips","shutter",
                                   "finish","quality_profile","kills"])
    rhythm=qc.get("rhythm",{})
    check_fields(r,"节奏",ref["rhythm"],rhythm,ref["rhythm"].keys())
    if rhythm.get("rendered_motion_frames")!=ref["rhythm"]["motion_frames"]:
        issue(r,"精修","实际方向模糊帧数不符")


def assess_media(r,m):
    r["media"]=m
    if not m["sync_equal"]:
        issue(r,"原声","原声事件、分组或淡出记录与重算结果不一致")
    for row in m["pictures"]:
        if row["similarity"]<.70:
            issue(r,"实片","原片与成片构图相关性偏低，复核第 %d 帧"%row["frame"],row["shot"],"review")
    score=m["audio"]["score"]
    if score is None or score<.80:
        issue(r,"原声","整轨与重算原声差异较大或无可比信号",severity="review")
    weak=[x["tick"] for x in m["audio"]["fire"] if x["score"] is None or x["score"]<.75]
    if weak:
        issue(r,"原声","请复听开火窗口 Tick "+" / ".join(map(str,weak)),severity="review")


def delivery(r,expected,folder,media,dest):
    import media_check as mc
    r["phase"]="delivery"
    try:
        actual=sb.read(folder/"timeline.json")
        qc=sb.read(folder/"qc.json")
        compare_timeline(r,expected,actual)
        check_qc(r,expected,qc)
        m,log=mc.inspect_media(media,folder,expected,dest)
        m["sync_equal"]=log==sb.read(folder/"sync.json")
        assess_media(r,m)
        if "binding" in qc:
            if qc["binding"]!=dict(storyboard=r["digest"],timeline=sb.digest(actual),movie=m["sha256"]):
                issue(r,"输出","成片、时间线或分镜与渲染时的摘要不同")
        elif "storyboard" in actual:
            issue(r,"输出","成片缺少渲染时的摘要",severity="review")
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,StopIteration,subprocess.SubprocessError) as exc:
        issue(r,"输出","成片证据不全或无法解码 · "+str(exc)[:240])


def status(r):
    return "error" if any(i["severity"]=="error" for i in r["issues"]) else "review" if r["issues"] else "pass"
