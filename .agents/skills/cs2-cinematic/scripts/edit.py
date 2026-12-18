"""Local edit from a recording plan. Does not launch Steam, CS2 or HLAE."""
from __future__ import annotations
import argparse
from datetime import datetime
from fractions import Fraction
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import uuid

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import setup_env as setup
import probes
from cutlist import assemble,require


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def info(media,path):
    require(path.is_file(),"找不到素材 "+str(path))
    result=sp.check_output([media/"ffprobe.exe","-v","error","-of","json","-show_streams",path],
                           timeout=45)
    return json.loads(result)["streams"]


def probe_source(media,folder):
    v=next(s for s in info(media,folder/"video.mp4") if s["codec_type"]=="video")
    a=next(s for s in info(media,folder/"audio.wav") if s["codec_type"]=="audio")
    rate=Fraction(v["avg_frame_rate"])
    frames=int(v["nb_frames"])
    require(rate in (240,480) and Fraction(v["r_frame_rate"])==rate and (v["width"],v["height"])==(1920,1080)
            and frames>0 and abs(float(a["duration"])-frames/float(rate))<.16,
            "请核对原片分辨率、帧率和原声长度。")
    return dict(fps=int(rate),usable=frames,path=str(folder))


def collect(plan,local,media,library=None,pinned=None):
    """Use only locally generated report folders matching this exact shot and demo."""
    ids={s["id"]:s for s in plan["shots"]}
    require(len(ids)==len(plan["shots"]) and all(re.fullmatch("S[0-9]{2,4}",s) for s in ids),
            "镜头编号异常。")
    takes={t["id"]:t for t in plan["takes"]}
    matches={}
    for d in (local/"takes").iterdir():
        if not re.fullmatch("[ST][0-9]{2,4}-CINE[a-f0-9]{12}",d.name):
            continue
        report=setup.checked(setup.checked(d)/"capture.json")
        if not report.is_file():
            continue
        item=read(report)
        sel=item.get("selection")
        if item.get("sha256")!=plan["sha256"] or not item.get("preview") or not item.get("source"):
            continue
        if not item.get("config",{}).get("exact") or item["config"].get("pending"):
            continue
        job=item["job"]
        if job.get("steam") and job["steam"]!=plan["player"]["id"]:
            continue
        if job["name"]!=plan["player"]["name"].strip().lower():
            continue
        if sel in ids:
            s=ids[sel]
            members=[sel]
            bounds=s["in_tick"],s["out_tick"]+1
        elif sel in takes:
            t=takes[sel]
            members=t["shots"]
            bounds=t["start_tick"],t["end_tick"]+1
        else:
            continue
        if (job["begin"],job["end"])!=bounds or not d.name.startswith(sel+"-"):
            continue
        for sid in members:
            if pinned and sid in pinned and pinned[sid]!=d.name:
                continue
            if (ids[sid]["kind"]=="pov")==bool(job["keys"]):
                continue
            matches.setdefault(sid,[]).append((report.stat().st_mtime_ns,d,item))
    result={}
    cache={}
    def probe(folder):
        if folder not in cache:
            cache[folder]=probe_source(media,folder)
        return cache[folder]
    for sid,options in matches.items():
        _,d,item=max(options,key=lambda r:r[0])
        src=probe(setup.checked(setup.checked(d/"raw")/"take0000"))
        require((src["fps"],src["usable"])==(item["job"]["fps"],item["source"]["frames"]),
                "素材与报告不一致。")
        event=next(x for x in item["events"] if x.startswith("START "))
        count=item["usable_source_frames"]
        require(src["usable"]-1<=count<=src["usable"],"无效的素材帧数。")
        result[sid]=[dict(src,origin=int(event.split()[1]),usable=count,label=d.name)]
    if library:
        data=read(library)
        require(data["sha256"]==plan["sha256"] and data["round"]==plan["round"],"旧素材映射与计划不一致。")
        for sid,items in data["shots"].items():
            require(sid in ids and 0<len(items)<=20,"旧素材编号或分段数量无效。")
            if sid in result:
                continue
            result[sid]=[]
            for v in items:
                path=Path(v["path"])
                require(path.is_absolute() and not str(path).startswith("\\\\") and path.is_dir(),
                        "旧素材请使用可信的本地绝对路径。")
                src=probe(path)
                require(0<=v["origin"]<1e7 and v["origin"]-1<=v["lo"]<v["hi"]<=
                        v["origin"]+src["usable"]*64/src["fps"]+1,"旧素材区间越界。")
                result[sid].append(dict(src,origin=v["origin"],lo=v["lo"],hi=v["hi"],label=path.parent.name))
    return result


def save(path,report):
    setup.commit(path,json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))


def run(args):
    local=setup.owned(setup.ROOT)
    cfg=setup.settings(local)
    require((local/"takes").is_dir(),"请先运行 Start.cmd。")
    require(args.plan.is_file() and args.plan.suffix.lower()==".json","请指定已生成的 plan.json。")
    media,_,reason=probes.media(cfg,setup.ROOT)
    require(media,reason)
    plan=read(args.plan)
    import continuity
    previous=read(args.match) if args.match else None
    require(not args.replace or previous is not None,"--replace 需配合 --match。")
    require(not (args.match and args.library),"旧工程映射不支持按帧对齐。")
    pinned=continuity.pin(plan,previous,args.replace) if args.match else None
    result=assemble(plan,collect(plan,local,media,args.library,pinned))
    if args.finish:
        from finish import configure
        custom={}
        if args.focus:
            data=read(args.focus)
            require(data["sha256"]==plan["sha256"] and data["round"]==plan["round"],
                    "精修参数与 Demo 或回合不匹配。")
            custom=data["shots"]
        configure(result,custom)
    print("画面处理",result.get("finish","base"),result.get("quality_profile",""))
    if getattr(args,"style",None):
        import style_profile
        style_profile.apply(args,result)
    if args.card_color is None:args.card_color="#62FF24"
    if not re.fullmatch("#[0-9a-fA-F]{6}",args.card_color):
        raise ValueError("请用 #RRGGBB 指定卡面颜色。")
    result["card_color"]=args.card_color
    if args.no_title or args.no_card:
        result["overlays"]=[o for o in result["overlays"] if not
            (args.no_card if o["kind"]=="card" else args.no_title)]
    if args.match:
        continuity.conform(result,previous,args.replace)
    result["card_style"]="custom" if args.card_layer else args.card_style
    if args.card_layer or args.logo:
        import hashlib
        asset=args.card_layer or args.logo
        require(not (args.card_layer and args.logo),"透明卡面与单独队标不能同时使用。")
        require(asset.is_file() and asset.stat().st_size<=600000000,"卡面文件不存在或过大。")
        with asset.open("rb") as f:
            digest=hashlib.sha256()
            for part in iter(lambda:f.read(1048576),b""):
                digest.update(part)
        result["card_asset_sha256"]=digest.hexdigest()
    for c in result["clips"]:
        print(c["shot"],c["kind"],c["source"],c["n"],c["moments"])
    dest=local/"exports"/(datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:6]+"-R%02d"%plan["round"])
    dest.mkdir()
    save(dest/"timeline.json",result)
    print("时间线",dest,"总帧数",result["frames"],"击杀帧",result["kills"],"叠层",result["overlays"],flush=True)
    if args.proof:
        from render_edit import proof
        proof(media,dest,result)
        print("精修对照",dest/"proof.html")
        return
    if args.render:
        from render_edit import render
        render(media,dest,result,args)
        print("已验证",dest/"highlight.mp4")
    else:
        print("仅生成时间线。")


def parse_args(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument("plan",type=Path)
    p.add_argument("--library",type=Path,help="可信的旧素材区间表，仅补齐缺失镜头")
    p.add_argument("--logo",type=Path,help="本地 PNG 队标")
    p.add_argument("--card-layer",type=Path,help="替换 ID 动画，640x272 120fps 600 帧带透明通道")
    quality=p.add_mutually_exclusive_group()
    quality.add_argument("--finish",action="store_true",default=True,help="默认按镜头启用 OpenCL 精修")
    quality.add_argument("--base",dest="finish",action="store_false",help="仅基础调色，关闭 OpenCL 精修")
    p.add_argument("--focus",type=Path,help="按镜头定制焦点、提亮和推镜")
    p.add_argument("--style",type=Path,help="本地风格 JSON，应用受支持的卡面和残局动画参数")
    p.add_argument("--card-color")
    p.add_argument("--card-style",choices=("classic","silver"),default="classic")
    p.add_argument("--match",type=Path,help="以本地旧 timeline.json 固定镜头、击杀及动画帧位")
    p.add_argument("--replace",nargs="+",default=[],help="仅这些无关键事件的镜头使用最新素材")
    p.add_argument("--no-title",action="store_true")
    p.add_argument("--no-card",action="store_true")
    output=p.add_mutually_exclusive_group()
    output.add_argument("--proof",action="store_true",help="输出无叠字的精修同帧对照")
    output.add_argument("--render",action="store_true")
    p.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    args=p.parse_args(argv)
    if not args.finish and (args.focus or args.proof):
        p.error("--base 与 --focus、--proof 不可同时使用。")
    if args.card_style=="silver":
        args.card_color="#CAD1DC"
    return args


def main():
    args=parse_args()
    if (args.render or args.proof) and not args.worker:
        local=setup.owned(setup.ROOT)
        exe=setup.python_for(local,setup.settings(local))
        return sp.call([exe,"-I","-B","-X","utf8",Path(__file__).resolve(),"--worker",*sys.argv[1:]])
    run(args)
    return 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (OSError,ValueError,KeyError,IndexError,TypeError,StopIteration,AttributeError,ImportError,
            OverflowError,sp.SubprocessError) as e:
        sys.exit("自动剪辑未完成，请检查录制计划、素材与环境。"+str(e))
