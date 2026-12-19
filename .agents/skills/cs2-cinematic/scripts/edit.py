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
import demo_source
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


def collect(plan,local,media,library=None,pinned=None,resolve=None):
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
    if resolve is not None:
        resolve(matches)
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


def use_rhythm(args,previous):
    if previous is None:
        return not args.legacy_timing
    if "rhythm" not in previous:
        require(not args.rhythm_demo,"此对照时间线使用旧版变速。若要重新编排，请移除 --match。")
        return False
    from rhythm import PROFILE
    require(previous["rhythm"].get("profile")==PROFILE and not args.legacy_timing,
            "对照时间线与本次节奏版本不同。保留原文件，重新编排时请移除 --match。")
    return True


def check_sources(media,local,plan,result,dest,history=False):
    import source_qc, source_qc_view
    report=source_qc.run(media,local,plan,result,history)
    source_qc_view.write(dest,report)
    return report["status"]


def export_folder(local,plan):
    dest=local/"exports"/(datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:6]+"-R%02d"%plan["round"])
    dest.mkdir()
    return dest


def run(args):
    local=setup.owned(setup.ROOT)
    cfg=setup.settings(local)
    require((local/"takes").is_dir(),"请先运行 Start.cmd。")
    require(args.plan.is_file() and args.plan.suffix.lower()==".json","请指定已生成的 plan.json。")
    media,_,reason=probes.media(cfg,setup.ROOT)
    require(media,reason)
    plan=read(args.plan)
    board=None
    if args.storyboard:
        import storyboard, post
        board=storyboard.read(args.storyboard)
        storyboard.check(plan,board)
        require(args.finish and not args.legacy_timing,"分镜后期需保留默认精修和自然原声。")
    import continuity
    previous=read(args.match) if args.match else None
    require(not args.replace or previous is not None,"--replace 需配合 --match。")
    require(not (args.match and args.library),"旧工程映射不支持按帧对齐。")
    pinned=continuity.pin(plan,previous,args.replace) if args.match else None
    fixed=None
    if board:
        import take_selection
        fixed=take_selection.active(local,plan,board)
    if fixed:
        if previous is not None:
            require(previous==fixed["timeline"],"请按当前固定时间线生成独立对照。")
        if args.replace:
            require(not set(args.replace).intersection(fixed["protected"]),"对照不能替换用户指定版本。")
            original=collect(plan,local,media,args.library,take_selection.pins(previous))
            take_selection.check_media(fixed,local,original)
            print("独立替换对照，不更新固定选片。")
            fixed=None
        else:
            pinned=take_selection.pins(fixed["timeline"])
    rhythm=None
    if use_rhythm(args,previous):
        from rhythm import Rhythm
        path=demo_source.locate(local,plan,args.rhythm_demo)
        rhythm=Rhythm(plan,path,media)
        if not (args.audit or args.check_sources or args.projection or args.check_structure or args.check_motion):
            demo_source.remember(local,plan["sha256"],path)
        print("默认赛事节奏 · 跨镜头变速与原速声音剪接",path.name,flush=True)
    else:
        print("沿用旧版变速与音频处理。",flush=True)
    resolve=None
    if board and previous is None and not fixed:
        import retakes
        picks=retakes.choices(args.take,board)
        def resolve(matches):
            retakes.resolve(plan,board,matches,picks,args.check_motion or args.check_sources,
                            media,lambda: export_folder(local,plan))
    elif args.take:
        require(fixed and not previous,"--take 不与对照或替换流程混用。")
        import retakes
        require(all(pinned.get(sid)==name for sid,name in retakes.choices(args.take,board).items()),
                "该镜头已有固定选片，不能用 --take 覆盖。")
    sources=collect(plan,local,media,args.library,pinned,resolve)
    if fixed:
        take_selection.check_media(fixed,local,sources)
    result=assemble(plan,sources,rhythm,board)
    if fixed:
        take_selection.check_timeline(fixed,result)
    if args.check_structure or args.check_motion:
        import structure_run
        dest=export_folder(local,plan)
        structure_run.run(media,local,plan,result,dest,motion=args.check_motion,
                          geometry=read(args.clearance_evidence) if args.clearance_evidence else None,
                          occlusion=read(args.occlusion_evidence) if args.occlusion_evidence else None)
        if args.check_motion and board is not None:
            import shot_check
            return shot_check.write(dest,local,plan,board,result,review=dest/"review.json")
        return 0
    if args.projection:
        import projection_run
        batch_report=storyboard.read(args.batch_report) if args.batch_report else None
        projection_run.run(media,local,cfg,export_folder(local,plan),plan,board,result,batch_report,
                           tracking=args.track_subjects, occlusion=args.check_occlusion,
                           clearance=args.check_clearance)
        return 0
    if args.check_sources:
        dest=export_folder(local,plan)
        state=check_sources(media,local,plan,result,dest,args.include_history)
        if board is not None:
            import shot_check
            if shot_check.write(dest,local,plan,board,result,source=dest/"source-qc.json",
                                review=args.motion_review):
                return 2
        return 2 if state=="error" else 0
    if args.finish:
        from finish import configure
        custom={}
        if args.focus:
            data=read(args.focus)
            require(data["sha256"]==plan["sha256"] and data["round"]==plan["round"],
                    "精修参数与 Demo 或回合不匹配。")
            custom=data["shots"]
        if board is not None:
            post.configure(board,args,result,custom)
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
        if board is not None:
            require(result["overlays"]==previous["overlays"],"已锁定旧时间线，包装帧位有变，请去掉 --match。")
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
    if board is not None:
        asset_hash=board["graphics"].get("design",{}).get("asset")
        require(not asset_hash or asset_hash==result.get("card_asset_sha256"),"卡面或队标与分镜指定文件不符。")
    if fixed:
        take_selection.check_timeline(fixed,result,full=True)
    for c in result["clips"]:
        print(c["shot"],c["kind"],c["source"],c["n"],c["moments"])
    dest=export_folder(local,plan)
    save(dest/"timeline.json",result)
    print("时间线",dest,"总帧数",result["frames"],"击杀帧",result["kills"],"叠层",result["overlays"],flush=True)
    if board is not None:
        import consistency, consistency_view
        batch_report=storyboard.read(args.batch_report) if args.batch_report else None
        audit=consistency.preflight(plan,board,result,local,batch_report)
        if args.audit:
            consistency.delivery(audit,result,args.audit,media,dest)
            state=consistency_view.write(dest,audit)
            return 2 if state=="error" else 0
        state=consistency_view.write(dest,audit)
        import shot_check
        if not args.render or state=="error":
            if shot_check.write(dest,local,plan,board,result,review=args.motion_review,conformance=state):
                print("执行核对或镜头检查有误，已保留时间线和报告，未开始渲染。")
                return 2
    if args.proof:
        from render_edit import proof
        proof(media,dest,result)
        print("精修对照",dest/"proof.html")
        return
    if args.render:
        from render_edit import render
        source_status=check_sources(media,local,plan,result,dest)
        if board is not None and shot_check.write(dest,local,plan,board,result,source=dest/"source-qc.json",
                                                  review=args.motion_review,conformance=state):
            print("存在明确的镜头或原片错误，未开始正式渲染。")
            return 2
        if source_status=="error":
            print("入剪原片存在异常，未开始正式渲染。")
            return 2
        render(media,dest,result,args)
        if board is not None:
            consistency.delivery(audit,result,dest,media,dest)
            state=consistency_view.write(dest,audit)
            if state!="pass" or read(dest/"shot-check.json")["status"]=="review":
                print("已保留输出，交付前请核对 consistency.html 和 shot-check.html。")
                return 2 if state=="error" else 0
        if source_status=="review":
            print("原片尚有待核对项，交付前请查看原片质检报告。")
        else:
            print("已验证",dest/"highlight.mp4")
    else:
        print("仅生成时间线。")


def parse_args(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument("plan",type=Path)
    p.add_argument("--storyboard",type=Path,help="应用已核对的分镜、剪辑参数与包装时机")
    p.add_argument("--take",action="append",default=[],help="复看后固定一次选片，格式为 S编号=本地素材编号，可重复")
    p.add_argument("--batch-report",type=Path,help="按同版 batch.json 逐条核对实录任务")
    p.add_argument("--motion-review",type=Path,help="将同版运动检查的 review.json 合入时间线、原片检查或正式渲染")
    timing=p.add_mutually_exclusive_group()
    timing.add_argument("--rhythm-demo",type=Path,help="手动定位原始 .dem，默认使用已核验的本地路径")
    timing.add_argument("--legacy-timing",action="store_true",help="复现旧工程的逐镜头变速和声音拉伸")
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
    output.add_argument("--projection",action="store_true",help="离线核对主体投影、原片与成片时钟，不渲染")
    output.add_argument("--track-subjects",action="store_true",help="离线投影并在独立环境追踪第三人称主体")
    output.add_argument("--check-occlusion",action="store_true",help="离线核对分镜保护区域与多区域遮挡线索")
    output.add_argument("--check-clearance",action="store_true",help="按实录机位核对人体净距、地面高度和运动路径")
    output.add_argument("--check-structure",action="store_true",help="离线全帧扫描及纹理、平面结构检查")
    output.add_argument("--check-motion",action="store_true",help="离线分析原片背景光流与多时间间隔连续性")
    p.add_argument("--clearance-evidence",type=Path,help="同一实录区间的 clearance.json")
    p.add_argument("--occlusion-evidence",type=Path,help="同一实录区间的 occlusion.json")
    output.add_argument("--check-sources",action="store_true",help="只扫描原片和入剪区间，不生成视频")
    p.add_argument("--include-history",action="store_true",help="原片检查时另查同计划的历史备选")
    output.add_argument("--audit",type=Path,help="核对已有导出目录的时间线、机位、成片和原声，不重新出片")
    output.add_argument("--proof",action="store_true",help="输出无叠字的精修同帧对照")
    output.add_argument("--render",action="store_true")
    p.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    args=p.parse_args(argv)
    if args.take and (not args.storyboard or args.match):
        p.error("--take 需要 --storyboard，不能用于 --match。")
    if args.motion_review and (not args.storyboard or args.projection or args.track_subjects or
                               args.check_occlusion or args.check_clearance or args.check_structure or
                               args.check_motion or args.audit or args.proof):
        p.error("--motion-review 仅用于同版 --storyboard 的时间线、--check-sources 或 --render。")
    if (args.clearance_evidence or args.occlusion_evidence) and not (args.check_motion and args.storyboard):
        p.error("实录证据仅用于 --check-motion 配合 --storyboard。")
    if args.check_occlusion:
        args.track_subjects=True
    if args.track_subjects or args.check_clearance:
        args.projection=True
    if args.projection and (not args.storyboard or args.legacy_timing or args.match):
        p.error("--projection 需要 --storyboard，不与旧版节奏或替换时间线混用。")
    if args.include_history and not args.check_sources:
        p.error("--include-history 仅用于 --check-sources。")
    if (args.check_sources or args.check_structure or args.check_motion) and (args.match or args.batch_report or args.legacy_timing):
        p.error("独立原片检查使用当前的原片选择和赛事节奏，不混用批次、替换或旧版剪辑。")
    if (args.audit or args.batch_report) and not args.storyboard:
        p.error("--audit 和 --batch-report 需要 --storyboard。")
    if not args.finish and (args.focus or args.proof):
        p.error("--base 与 --focus、--proof 不可同时使用。")
    if args.card_style=="silver":
        args.card_color="#CAD1DC"
    return args


def main():
    args=parse_args()
    if not args.worker and (args.render or args.proof or not args.legacy_timing):
        local=setup.owned(setup.ROOT)
        exe=setup.python_for(local,setup.settings(local))
        return sp.call([exe,"-I","-B","-X","utf8",Path(__file__).resolve(),"--worker",*sys.argv[1:]])
    return run(args) or 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (OSError,ValueError,KeyError,IndexError,TypeError,StopIteration,AttributeError,ImportError,
            OverflowError,sp.SubprocessError) as e:
        sys.exit("自动剪辑未完成，请检查录制计划、素材与环境。"+str(e))
