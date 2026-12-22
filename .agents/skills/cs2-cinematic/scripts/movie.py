"""02-C3/C4. Build a whole movie from a reviewed production queue, offline only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import consistency
import cutlist
import edit
import finish
import movie_cache
import movie_timeline
import post
import production
import project
import project_files as files
import rhythm
import setup_env as setup
import shot_sanity
import source_qc
import storyboard
from demo_index import need


def selections(state, env):
    """Rebind by plan, camera, raw inputs and selection. A note need not invalidate a take."""
    q = state.get("queue")
    need(q and q["schema"]=="cs2-production/1" and not q["paused"], "需要已完成选片的采集清单。")
    if state["workflow"]["mode"]!="A":
        need(state["design"] and state["approved_design"]==state["design"]["revision"]
             and all(c["board"] and c["board"]["stage"]=="review" for c in state["clips"].values()),
             "请先确认本版设计及终版分镜。")
    jobs = production.plan.compile_jobs(state, env[1]["cs2"])
    need(set(jobs)==set(q["tasks"]), "当前选片未覆盖全片，请重新离线准备完整清单。")
    refs = {(a["clip"], Path(a["path"])):a for a in state["assets"] if a["kind"]=="take"}
    sections = {}
    for label, spec in jobs.items():
        t = q["tasks"][label]
        need(spec["board"]["stage"]=="review" and t["state"]=="selected"
             and all(t.get(k)==v for k,v in spec["info"].items()),
             label+" 未选片或机位有变，请重新核对。")
        name = t["selected"]
        row = next((v for v in t["candidates"] if v["folder"]==name), None)
        need(row and re.fullmatch(production.plan.FOLDER,name)
             and any(e["action"]=="select" and e["task"]==label and e["folder"]==name
                     and e["binding"]==t["binding"] for e in state["history"]),
             label+" 原片不在复核清单。")
        folder = production.guard.plain(env[0],"takes",name)
        key = t["clip"]
        ref = refs.get((key,folder/"capture.json"))
        need(ref and all(Path(ref[k]["path"]) == folder/"raw"/"take0000"/f
                         for k,f in (("video","video.mp4"),("audio","audio.wav"))), label+" 选片尚未绑定。")
        entry = production.plan.source_entry(spec,row["variant"],name)
        result = production.batch.verify_result(folder,entry,spec["plan"]["sha256"])
        need(storyboard.digest(result)==row["digest"], label+" 实录验收已失效。")
        sec = sections.setdefault(key,dict(spec=spec, pins={}, sources={}, review=[]))
        for sid in t["shots"]:
            need(sid not in sec["pins"], label+" 选片冲突。")
            sec["pins"][sid] = name
            sec["sources"][sid] = ref
        if t.get("post_review"):
            sec["review"].append(label)
    need(list(sections)==list(state["clips"]), "全片顺序异常。")
    return sections


def build_section(sec, local, media, review=None, style=None, analysis=None):
    spec = sec["spec"]
    plan, board = spec["plan"], spec["board"]
    sources = edit.collect(plan,local,media,pinned=sec["pins"])
    sources = {sid:sources[sid] for sid in sec["pins"] if sid in sources}
    need(set(sources)==set(sec["pins"]), "指定原片不完整，禁止以最新实录自动替换。")
    # Reuse only the numeric analysis for exactly this board and these verified inputs.
    # Always rebind paths from the reviewed selection and rerun conformance checks.
    cached = None
    if analysis:
        folder,version = analysis
        identity = storyboard.digest([version,board["digest"],sec["pins"],
            {k:[row[x]["sha256"] for x in ("video","audio")]+[row["sha256"]]
             for k,row in sec["sources"].items()}])
        record = setup.checked(folder/(identity+".json"))
        if record.is_file() and record.stat().st_nlink==1:
            try:
                row = storyboard.read(record)
                if (row["identity"]==identity and
                        row["seal"]==storyboard.digest([identity,row["data"]])):
                    cached = row["data"]
            except (ValueError,TypeError,KeyError):
                pass
    if cached is None:
        r = cutlist.assemble(plan,sources,rhythm.Rhythm(plan,spec["demo"],media),board)
        qc = source_qc.run(media,local,plan,r)
        if analysis and qc["status"]!="error" and not record.exists():
            data = json.loads(json.dumps([r,qc],allow_nan=False))
            movie_cache.save(record,dict(identity=identity,data=data,seal=storyboard.digest([identity,data])))
    else:
        r,qc = cached
        for clip in r["clips"]:
            src = sources[clip["shot"]][0]
            need(clip["source"]==src["label"] and clip["fps"]==src["fps"]
                 and clip["origin"]==src["origin"] and 0<=clip["first"]<clip["first"]+clip["count"]<=src["usable"],
                 "采样信息和原片不符。")
            clip["path"]=src["path"]
    args = SimpleNamespace(finish=True,legacy_timing=False,no_title=False,no_card=False,
                           card_layer=None,card_style="classic",logo=None,card_color=None,style=style)
    finish.configure(r,post.configure(board,args,r,{}))
    if style:
        import style_profile
        style_profile.apply(args,r)
    r["style"] = {k:getattr(args,k,None) for k in ("card_style","beats","phases")}
    r.update(card_color=args.card_color or "#62FF24", card_style=args.card_style)
    r["style"]["card_color"] = r["card_color"]
    audit = consistency.preflight(plan,board,r,local)
    motion = storyboard.read(files.safe_file(review.with_name("motion.json"))) if review else None
    shots = shot_sanity.build(plan,board,r,local,qc,storyboard.read(review) if review else None,motion)
    checks = dict(conformance=consistency.status(audit), source=qc["status"], shots=shots["status"],
                  motion=bool(review), minor=sec["review"], issues=audit["issues"]+shots["issues"],
                  analysis_reused=cached is not None,
                  windows=[dict(shot=c["shot"], **flag) for c in qc["clips"] for flag in c["issues"]
                           if flag["severity"]!="context"])
    need("error" not in (checks["conformance"], checks["source"], checks["shots"]),
         "镜头、原片或分镜检查失败 "+str(checks["issues"])[:500])
    decisions = {d["id"]:d for d in board["shots"]}
    for c in r["clips"]:
        decision = decisions[c["shot"]]
        c["limits"] = {k:decision.get(k) for k in ("allow","locks","protection")}
        ref = sec["sources"][c["shot"]]
        need(c["source"]==sec["pins"][c["shot"]] and
             Path(c["path"])/"video.mp4"==Path(ref["video"]["path"]), "时间线混用了其他选片。")
        c["fingerprints"] = {k:ref[k]["sha256"] for k in ("video","audio")}
    return r, checks


def build(state, env, recipe, reviews=None, style=None, folder=None, *, suggest_music=False):
    sections = selections(state,env)
    reports, checks = {}, {}
    need(not set(reviews or {})-set(sections), "运动证据不属于本片。")
    analysis = None
    if folder:
        from media_check import file_digest
        code = sorted(Path(__file__).parent.glob("*.py"))
        analysis = movie_cache.directory(folder,"analysis"),storyboard.digest(
            [file_digest(f) for f in [*code,env[2]/"ffmpeg.exe",env[2]/"ffprobe.exe"]])
    for key, sec in sections.items():
        reports[key], checks[key] = build_section(sec,env[0],env[2],(reviews or {}).get(key),style,analysis)
    report = movie_timeline.compose(reports,recipe,(state["music"] or {}).get("sha256"))
    if suggest_music:
        import music_plan
        proposal=music_plan.suggest(music_plan.scan(env[2],state["music"]["path"]),report,recipe)
        trial=movie_timeline.compose(reports,proposal["recipe"],state["music"]["sha256"])
        return dict(proposal,kills=trial["kills"],original_kills=report["kills"],review=trial["review"])
    report["checks"] = checks
    report["recipe"] = recipe
    report["changes"] = state["changes"]
    return report


def execute(root, key, revision, *, recipe=None, reviews=None, style=None, uhd=False, plan_only=False, suggest_music=False):
    import movie_render
    path = project.location(root,key)
    def snapshot():
        need(not path.with_name(".updating").exists(), "工程正在更新。")
        s = project.read(path)
        need(s["revision"]==revision, "工程有更新，请刷新版本。")
        return s
    state = snapshot()
    for ref in files.active_refs(state):
        files.verify(ref,full=True)
    env = production.environment(root)
    if suggest_music:
        need(plan_only and state["music"],"仅有配乐的离线计划可试算节拍。")
    r = build(state,env,{} if recipe is None else recipe,reviews,style,None if plan_only else path.parent,
              suggest_music=suggest_music)
    def unchanged():
        need(snapshot()==state, "工程在合成期间发生变化。")
        for ref in files.active_refs(state):
            files.verify(ref)
    unchanged()
    if suggest_music:
        return r
    if plan_only:
        return dict(review=r["review"],project=key,frames=r["frames"],kills=r["kills"],cuts=r["cuts"],mix=r["mix"],
                    checks=r["checks"],pending=state["changes"])
    return movie_render.render(path.parent,env[2],state,r,uhd,unchanged)


def main(argv=None, root=setup.ROOT):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("plan","render"))
    p.add_argument("id")
    p.add_argument("--expect",type=int,required=True)
    p.add_argument("--recipe",type=Path)
    p.add_argument("--style",type=Path)
    p.add_argument("--motion-review",action="append",default=[])
    p.add_argument("--suggest-music",action="store_true")
    p.add_argument("--4k",action="store_true",dest="uhd")
    args = p.parse_args(argv)
    try:
        reviews = {}
        for item in args.motion_review:
            key,sep,f = item.partition("=")
            need(sep and key not in reviews, "用 P01=review.json 绑定每段运动证据。")
            reviews[key] = files.safe_file(f)
        result = execute(root,args.id,args.expect,
                         recipe=files.record_json(args.recipe)[1] if args.recipe else None,
                         reviews=reviews,style=files.safe_file(args.style) if args.style else None,
                         uhd=args.uhd,plan_only=args.action=="plan",suggest_music=args.suggest_music)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
        return 0
    except (OSError,ValueError,TypeError,KeyError,IndexError,StopIteration,subprocess.SubprocessError) as exc:
        print("全片合成停止。",exc,file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
