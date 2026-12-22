"""Ordered local CS2 capture queue. No launch unless --record and explicit IDs."""
from __future__ import annotations
import argparse
import configparser
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import capture
import config_guard as guard
from config_guard import require
import director
import camera_motion
import storyboard
import navmesh
import probes
import setup_env as setup
from batch_view import page


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def prepare(plan,ids,floor,cameras=(),board=None):
    decisions={}
    if board is not None:
        storyboard.check(plan,board)
        require(not cameras,"不能同时指定分镜和外部机位，请先修订分镜。")
        decisions={x["id"]:x for x in board["shots"]}
        if ids is None:
            ids=list(dict.fromkeys(x["source"] for x in board["shots"] if x["level"]!="optional"))
    overrides={}
    for cam in cameras:
        sid=cam["shot"]
        require(isinstance(sid,str) and sid not in overrides,"指定机位编号无效或重复。")
        overrides[sid]=cam
    ids=ids if ids is not None else [v["id"] for v in plan["takes"]]
    require(0<len(ids)<=300 and len(set(ids))==len(ids),"批次为空、过长或有重复编号。")
    require(len({x[0] for x in ids})==1,"请使用同一类编号，避免 S 与 T 重复录制。")
    jobs=[]
    for selection in ids:
        base=capture.job(plan,selection)
        take=next(t for t in plan["takes"] if selection==t["id"] or selection in t["shots"])
        shots=take["shots"] if selection.startswith("T") else [selection]
        shot=next(s for s in plan["shots"] if s["id"]==shots[0])
        item=dict(id=selection,shots=shots,title=shot["title"] if len(shots)==1 else "第一人称连续素材",
                  state="queued",job=base,override=None)
        if base["keys"]:
            cam=overrides.pop(shot["id"],None)
            custom=capture.job(plan,selection,cam)["keys"] if cam is not None else None
            if board is not None:
                choice=decisions[shot["id"]]
                ranked=camera_motion.rank(shot,choice,floor,plan["sha256"])
                item["title"]=choice["purpose"]
                item["motion"]=dict(shot=shot["id"],level=choice["level"],action=choice["action"],
                                    movement=choice["movement"],locks=choice["locks"],
                                    explicit="camera" in choice,event=shot["event_tick"])
                if ranked["selected"]["params"]["move"]=="two_shot" or shot["kind"]=="flash_low":
                    item["motion"]["point"]=shot.get("point")
            else:
                ranked=director.rank(shot,floor,custom)
            override=dict(sha256=plan["sha256"],shot=shot["id"],keys=ranked["selected"]["keys"])
            item.update(camera=ranked,override=override,job=capture.job(plan,selection,override),
                        span=[shot["in_tick"],shot["out_tick"]])
        jobs.append(item)
    require(not overrides,"指定机位不属于所选第三人称镜头。")
    return jobs


def signature(plan,jobs):
    return guard.sha(guard.encoded([plan["sha256"],plan["round"],
        [[x["id"],x["shots"],x["job"]] for x in jobs]]))


def size(jobs,demosize):
    frames=sum((x["job"]["end"]-x["job"]["begin"])*x["job"]["fps"]/64 for x in jobs)
    return round(frames*3110400+len(jobs)*demosize)


def save(folder,report):
    setup.commit(folder/"batch.json",json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False))
    if not report.get("json_only"):
        setup.commit(folder/"index.html",page(report))

def finish_warnings(local,cfg):
    """Test the same GPU path as rendering. Capture remains usable on a separate machine."""
    issues=[]
    if not probes.compiler():
        issues.append("缺少 64 位 .NET Framework 4.x 编译器 csc.exe")
    try:
        exe=setup.python_for(local,cfg)
        probes.run([exe,"-I","-B","-X","utf8",HERE/"finish.py","--check"],timeout=60)
    except (OSError,ValueError,subprocess.SubprocessError):
        issues.append("OpenCL 精修预检失败，请核对显卡驱动和项目解析环境中的 NumPy")
    return issues


def verify_result(folder,entry,digest):
    data=read(guard.plain(folder,"capture.json"))
    match=data["config"]
    require(data["selection"]==entry["id"] and data["sha256"]==digest and data["job"]==entry["job"],
            "素材与本次任务不符。")
    require(match["exact"] and match["restored"] and match["launch_match"] and not match["pending"],
            "录制配置未完全还原，暂停批次。")
    require(data["source"]["fps"]==entry["job"]["fps"] and data["preview"]["fps"]==120
            and data["usable_source_frames"]>0,"缺少已校验的音画。")
    files=["capture.json","preview.mp4","raw/take0000/video.mp4","raw/take0000/audio.wav"]
    hashes={}
    for name in files:
        p=guard.plain(folder,*name.split("/"))
        require(p.is_file() and p.stat().st_size>0,"缺少批次文件。")
        hashes[name]=capture.fingerprint(p)
    return dict(folder=folder.name,hashes=hashes,usable=data["usable_source_frames"],
                frames=data["source"]["frames"],preview_frames=data["preview"]["frames"])


def resume(local,previous,report):
    require(previous["schema"]==report["schema"] and previous["signature"]==report["signature"],
            "批次、顺序或机位已更改，不能沿用原进度。")
    require(len(previous["jobs"])==len(report["jobs"]),"任务数不匹配。")
    for old,new in zip(previous["jobs"],report["jobs"]):
        require(old["id"]==new["id"],"任务顺序不匹配。")
        if old["state"]=="queued":
            continue
        require(old["state"]=="done","上次任务中断或异常，先核对配置及已有素材，再单独选择剩余编号。")
        result=old["result"]
        name=result["folder"]
        require(re.fullmatch(re.escape(new["id"])+r"-CINE[0-9a-f]{12}",name),"素材目录不合法。")
        require(verify_result(guard.plain(local,"takes",name),new,report["sha256"])==result,
                "成品或记录已改变，停止续录。")
        new.update(state="done",result=result)


def execute(args,folder,report,profile,account):
    def check():
        guard.game_closed()
        require(account==str(guard.active_user()) and not profile.status()["pending"],
                "当前 Steam 账号或恢复状态异常。")
        return profile.current(account),guard.launch_digest(profile.steam,account)
    baseline=check()
    for entry in report["jobs"]:
        if entry["state"]=="done":
            continue
        require(check()==baseline,"账号配置或 Steam 启动项变化，未开始下一条。")
        entry["state"]="running"
        save(folder,report)
        try:
            print("采集",entry["id"],flush=True)
            task=argparse.Namespace(plan=args.plan,demo=args.demo,shot=entry["id"],camera=None,record=True)
            dest=capture.capture(task,override=entry["override"],expected=(report["sha256"],entry["job"]),
                                 account=account)
            require(check()==baseline,"退出后配置未通过逐字节核对。")
            entry.update(result=verify_result(dest,entry,report["sha256"]),state="done")
        except BaseException:
            entry["state"]="stopped"
            save(folder,report)
            raise
        save(folder,report)
        if (folder/"pause").exists():
            print("已按请求在镜头之间暂停。")
            break


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument("plan",type=Path)
    p.add_argument("demo",type=Path)
    p.add_argument("--select",nargs="+",help="选择 S 镜头或 T 素材编号，默认离线规划全部 T")
    p.add_argument("--record",action="store_true",help="显式授权后仅采集列出的条目")
    p.add_argument("--resume",help="复核旧批次，跳过完成项")
    p.add_argument("--camera",action="append",type=Path,default=[],help="指定一个机位文件，可重复传入")
    p.add_argument("--storyboard",type=Path,help="使用本次 B 模式分镜与运镜参数，默认仅离线规划")
    args=p.parse_args(argv)
    require(not args.record or args.select,"实录必须逐项列出用户已授权的编号。")
    local=setup.owned(setup.ROOT)
    require((local/"takes").is_dir(),"请先初始化工作区。")
    cfg=setup.settings(local)
    paths=probes.locations(setup.ROOT,cfg)
    plan=read(args.plan)
    require(args.demo.suffix.lower()==".dem" and capture.fingerprint(args.demo)==plan["sha256"],
            "原始 Demo 与计划指纹不匹配。")
    floor,msg=navmesh.load(paths["cs2"],plan["map"])
    board=storyboard.read(args.storyboard) if args.storyboard else None
    jobs=prepare(plan,args.select,floor,[read(f) for f in args.camera],board)
    report=dict(schema="cs2-batch/1",signature=signature(plan,jobs),sha256=plan["sha256"],
                map=plan["map"],round=plan["round"],navigation=msg,jobs=jobs,
                estimate=size(jobs,args.demo.stat().st_size),live=args.record)
    if board is not None:
        report["storyboard"]=dict(version=board["version"],digest=board["digest"])
        report["signature"]=storyboard.digest([report["signature"],board["digest"]])
    root=guard.plain(local,"batches")
    root.mkdir(exist_ok=True)
    if args.resume:
        require(re.fullmatch(r"[a-f0-9]{16}",args.resume),"续录编号不正确。")
        resume(local,read(guard.plain(root,args.resume,"batch.json")),report)
    folder=root/uuid.uuid4().hex[:16]
    folder.mkdir()
    for entry in jobs:
        if entry["override"]:
            for i,choice in enumerate([entry["camera"]["selected"],*entry["camera"]["backups"]]):
                cam=dict(entry["override"],keys=choice["keys"])
                guard.durable_new(folder/(entry["id"]+"-"+str(i)+".json"),guard.encoded(cam))
    save(folder,report)
    if board is not None and not args.record:
        import projection_run,clearance_run
        clearance_run.save(folder,clearance_run.preview(plan,board,jobs,floor,msg))
        projection_run.save_json(folder/"projection-design.json",projection_run.design(plan,board,jobs))
    todo=[x for x in jobs if x["state"]!="done"]
    print("批次",folder/"index.html",flush=True)
    print(msg,len(jobs),"条，待处理",len(todo),"条，需预留约",
          round(size(todo,args.demo.stat().st_size)/setup.GiB+1,2),"GiB",flush=True)
    if not args.record or not todo:
        print("未启动游戏。")
        return 0
    require(all(paths.values()),"请先检查运行环境。")
    account=str(guard.active_user())
    require(account!="0","请先登录 Steam。")
    profile=guard.Guard(paths["steam"],local,account)
    require(shutil.disk_usage(local).free>size(todo,args.demo.stat().st_size)+setup.GiB,"整批空间不足。")
    for item in todo:
        task=argparse.Namespace(plan=args.plan,demo=args.demo,shot=item["id"],camera=None,record=False)
        capture.capture(task,override=item["override"],expected=(report["sha256"],item["job"]),account=account)
    if board is not None:
        report["finish_warnings"]=finish_warnings(local,cfg)
        if report["finish_warnings"]:
            print("注意　本机当前无法按分镜精修导出。"+"。".join(report["finish_warnings"])+
                  "。仍可采集原片，未切换到基础版。",flush=True)
    execute(args,folder,report,profile,account)
    print("已完成",sum(x["state"]=="done" for x in jobs),"条。")
    return 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (OSError,ValueError,KeyError,IndexError,TypeError,StopIteration,AttributeError,OverflowError,
            subprocess.SubprocessError,configparser.Error) as err:
        sys.exit("批次已停止，请核对本地报告和配置状态。"+str(err))
