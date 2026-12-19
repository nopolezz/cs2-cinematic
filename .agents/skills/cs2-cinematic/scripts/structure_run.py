"""Opt-in source structure review. No rendering or mutation of the timeline."""
from pathlib import Path
import json
import subprocess as sp

import source_metrics
import source_qc
import structure_view
import tracking_run
import setup_env as setup
from cutlist import require


def request(media,local,plan,tl):
    import edit
    require(plan["sha256"]==tl["sha256"] and plan["round"]==tl["round"] and tl["fps"]==120,
            "计划与入剪区间不匹配。")
    sources = []
    for folder,items,_,_ in source_qc.source_list(plan,tl["clips"],local,False):
        path = setup.checked(folder/"video.mp4")
        probe = edit.probe_source(media,folder)
        video = next(v for v in edit.info(media,path) if v["codec_type"]=="video")
        require(0<probe["usable"]<=120*probe["fps"] and not source_metrics.packet_clock(media,path,video),
                "原片帧数或时间戳不连续，请先核对 02-A。")
        parts = []
        for i,c in items:
            require(0<=c["first"]<c["first"]+c["count"]<=probe["usable"] and c["fps"]==probe["fps"],
                    "入剪区间与原片不匹配。")
            part = {k:c[k] for k in ("shot","kind","first","count","fps","a","b","legacy","source","origin")}
            parts.append(dict(index=i,**part))
        sources.append(dict(path=str(path),parts=parts))
    require(sources,"时间线为空。")
    return dict(ffmpeg=str(media/"ffmpeg.exe"),sources=sources)


def scan(media,local,plan,tl,motion=False):
    exe = tracking_run.interpreter(local)
    data = request(media,local,plan,tl)
    if motion:
        import flow_run
        flow_run.prepare(data,local,plan,tl)
    result = sp.run([exe,"-I","-B","-X","utf8",Path(__file__).with_name("structure_worker.py")],
                    input=json.dumps(data,allow_nan=False),encoding="utf8",errors="replace",
                    capture_output=True,timeout=2400)
    if result.returncode:
        raise ValueError("独立画面结构检查未完成。"+result.stderr[-480:])
    report = json.loads(result.stdout)
    require(len(report["clips"])==len(tl["clips"]),"画面结构检查漏段。")
    for i,(c,r) in enumerate(zip(tl["clips"],report["clips"],strict=True),1):
        require(r["index"]==i and r["d1"]["count"]==c["count"] and r["d2"]["count"]>0
                and all(c[k]==r[k] for k in ("source","shot","fps","first","count","a","b")),
                "原片扫描结果与片段不符。")
    report.update(schema="cs2-structure/1",round=plan["round"],sha256=plan["sha256"],
                  storyboard=tl.get("storyboard",{}).get("digest"),grid=[8,5],
                  sources=len(data["sources"]),scanned=sum(c["count"] for c in tl["clips"]))
    return report


def run(media,local,plan,tl,dest,motion=False,geometry=None,occlusion=None):
    report=scan(media,local,plan,tl,motion)
    if motion:
        import flow_run
        return flow_run.save(report,dest,geometry,occlusion)
    setup.commit(dest/"structure.json",json.dumps(report,allow_nan=False,ensure_ascii=False,separators=(",",":")))
    setup.commit(dest/"structure.html",structure_view.page(report))
    print("画面结构",dest/"structure.html",flush=True)
