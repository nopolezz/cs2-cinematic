"""03-1 / 03-2 offline planning. No recording, replacement or rendering."""
from pathlib import Path
from collections import Counter
import argparse
import json
import sys
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parent))
import storyboard
import camera_motion
import review_run
import repair_camera as camera
import repair_policy as policy
import setup_env as setup
from cutlist import require


def validate(plan,board,review,motion):
    storyboard.check(plan,board)
    require(board["stage"]=="review","请使用同一版待确认或已确认的终版分镜。")
    require(review["schema"]=="cs2-review/1" and motion["schema"]=="cs2-motion/2"
            and board["digest"]==review["storyboard"]==motion["storyboard"]
            and plan["round"]==review["round"]==motion["round"]
            and plan["sha256"]==review["sha256"]==motion["sha256"],"计划、分镜与质检版本不一致。")
    expected=[d["id"] for d in board["shots"] if d["level"]!="optional"]
    decisions={d["id"]:d for d in board["shots"]}
    clips=review["clips"]
    require(list(dict.fromkeys(c["shot"] for c in clips))==expected and len(clips)==len(motion["clips"]),
            "镜头顺序或数量不符。")
    for i,(c,m) in enumerate(zip(clips,motion["clips"]),1):
        require(i==c["index"]==m["index"] and c["fps"] in (240,480) and c["first"]>=0 and c["count"]>0
                and all(c[k]==m[k] for k in ("shot","source","fps","first","count"))
                and c["mask"]==m["mask_mode"] and m["kind"]==decisions[c["shot"]]["kind"],
                "原片来源、帧号或视角不一致。")
        require(c["mask"]!="recorded" or m.get("keys_digest"),"实录机位缺少来源摘要。")
        for e in c["events"]:
            require(c["first"]<=e["start"]<=e["last"]<c["first"]+c["count"]
                    and e["level"] in ("priority","review","context","uncertain"),"质检事件或范围异常。")
        require(c["queue"]==review_run.queue(c["events"],c["fps"]),"复看窗口已改变，请重新生成质检。")


def build(plan,board,review,motion,floor,observations=None,survey=False):
    validate(plan,board,review,motion)
    signature=storyboard.digest(review)
    inputs=policy.verified(observations,review,signature)
    shots={s["id"]:s for s in plan["shots"]}
    decisions={s["id"]:s for s in board["shots"]}
    mult=Counter(c["shot"] for c in review["clips"])
    uses=Counter(c["source"] for c in review["clips"])
    results=[]
    library={}
    def propose(s,d,m,issue):
        recorded=m.get("keys_digest")
        ref=s["id"]+"-"+issue+"-"+(recorded or "design")
        if ref not in library:
            library[ref]=camera.propose(s,d,floor,plan["sha256"],recorded,issue)
        return ref

    for c,m in zip(review["clips"],motion["clips"]):
        sid=c["shot"]
        s,d=shots[sid],decisions[sid]
        multi=mult[sid]>1 or uses[c["source"]]>1
        notes=inputs.get(c["index"],[])
        tasks=[]
        for note in notes:
            task=policy.decision(s,d,dict(c,multiple=multi,origin=m["origin"]),note)
            if task["action"]=="camera":
                ref=propose(s,d,m,task["issue"])
                task["ref"]=ref
                if not library[ref]["selected"]:
                    task.update(action="blocked",why="无通过预检的不同机位或缺少导航依据，保留原片。")
            tasks.append(dict(task,observation=note))
        # Only an explicit review of the entire interval can resolve its warning.
        for window in c["queue"]:
            if any(x["first"]<=window["start"] and x["last"]>=window["last"]
                   and (window["level"]!="priority" or x["issue"] in policy.TECH|policy.CAMERA) for x in notes):
                continue
            codes=window["reasons"]
            task=policy.result(2,"review","先看对应原片，区分正常动作和真实缺陷。",window=window)
            if "inside_proxy" in codes or "near_clip" in codes or "below" in codes:
                issue="ground" if "below" in codes else "close"
                if camera.permitted(d):
                    task["ref"]=propose(s,d,m,issue)
            tasks.append(task)
        gaps=[e for e in c["events"] if e["level"]=="uncertain"]
        if gaps:
            tasks.append(policy.result(2,"review","有证据缺口，不能仅凭自动检测判定正常。",gaps=gaps))
        if not tasks:
            tasks.append(policy.result(0,"keep","未触发需要修正的线索，保留现有选片。"))
        entry=dict(index=c["index"],shot=sid,source=c["source"],first=c["first"],count=c["count"],
                   fps=c["fps"],kind=s["kind"],purpose=d["purpose"],locks=d["locks"],allow=d["allow"],
                   move=d.get("camera",{}).get("move",camera_motion.DEFAULTS.get(s["kind"])),
                   mask=c["mask"],multiple=multi,protection=d.get("protection"),tasks=tasks,
                   level=max(t["level"] for t in tasks))
        if survey and s["kind"]!="pov":
            entry["survey"]=propose(s,d,m,"survey")
        results.append(entry)
    return dict(schema="cs2-repair-plan/1",round=plan["round"],sha256=plan["sha256"],
                storyboard=board["digest"],review_digest=signature,motion_digest=storyboard.digest(motion),
                offline_only=True,record_authorized=False,applied=False,clips=results,library=library,
                levels=dict(Counter(str(e["level"]) for e in results)),
                actions=dict(Counter(t["action"] for e in results for t in e["tasks"])))


def parse(argv=None):
    parser=argparse.ArgumentParser(allow_abbrev=False,description="仅生成离线修正预案")
    parser.add_argument("plan",type=Path)
    parser.add_argument("--storyboard",type=Path,required=True)
    parser.add_argument("--review",type=Path,required=True)
    parser.add_argument("--observations",type=Path)
    parser.add_argument("--survey",action="store_true",help="附加第三人称机位预检，不计为补录需求")
    return parser.parse_args(argv)


def run(args):
    import probes,navmesh,repair_view
    local=setup.owned(setup.ROOT)
    exports=setup.checked(local/"exports")
    require(exports.is_dir(),"缺少项目初始化目录。")
    require(args.review.name=="review.json","请选择视觉质检目录的 review.json。")
    plan,board,review,motion=[storyboard.read(p) for p in
        (args.plan,args.storyboard,args.review,args.review.with_name("motion.json"))]
    obs=storyboard.read(args.observations) if args.observations else None
    paths=probes.locations(setup.ROOT,setup.settings(local))
    floor,navigation=navmesh.load(paths["cs2"],plan["map"])
    report=build(plan,board,review,motion,floor,obs,args.survey)
    report["navigation"]=navigation
    html=repair_view.page(report)
    dest=exports/("repair-"+uuid.uuid4().hex[:12])
    dest.mkdir()
    template=dict(schema="cs2-observations/1",review_digest=report["review_digest"],observations=[])
    for name,value in (("repair",report),("observations-template",template)):
        setup.commit(dest/(name+".json"),json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2))
    setup.commit(dest/"repair.html",html)
    print("离线修正预案",dest/"repair.html",flush=True)


if __name__=="__main__":
    try:
        run(parse())
    except (ValueError,OSError,TypeError,KeyError,IndexError,AttributeError,OverflowError) as e:
        sys.exit("离线修正规划未完成。"+str(e))
