"""03-3-E4-A/B. Check isolated replacement timelines and render silent visual tests only."""
import argparse
from pathlib import Path
import sys
import tempfile
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parent))
import demo_source
import edit
import probes
import render_edit
import rhythm
import selection_policy
import setup_env as setup
import storyboard as sb
import take_selection as ts
import trial_plan
import trial_render
import version_pairs
from cutlist import require


def parse(argv=None):
    p=argparse.ArgumentParser(allow_abbrev=False,description="离线替换验证，默认只核对时间线")
    p.add_argument("plan",type=Path)
    for name in ("storyboard","versions","library","logo","card-layer","rhythm-demo"):
        p.add_argument("--"+name,type=Path,required=name in ("storyboard","versions"))
    p.add_argument("--sandbox")
    p.add_argument("--survey",action="store_true",help="诊断所有历史配对，含已淘汰版本")
    p.add_argument("--preview",action="store_true",help="生成无声局部试渲染")
    return p.parse_args(argv)


def run(a):
    local=setup.owned(setup.ROOT)
    media,_,reason=probes.media(setup.settings(local),setup.ROOT)
    require(media,reason)
    plan,board=map(sb.read,(a.plan,a.storyboard))
    sb.check(plan,board)
    store=ts.registry(local,plan,board,a.sandbox)
    entry=store.current()
    require(entry and entry[1],"请先确认同一分镜的固定时间线。")
    state,snapshot=entry
    base=snapshot["timeline"]
    def verify():
        require(store.current()==entry,"正式选片已变化，本轮结果不可用。")
        sources=edit.collect(plan,local,media,a.library,ts.pins(base))
        ts.check_media(snapshot,local,sources)
    verify()
    report=sb.read(a.versions)
    decision=selection_policy.decide(snapshot,board,report,sb.read(a.versions.with_name("comparison.json")))
    pairs=[(q,decision["clips"][q["index"]-1]) for q in report["pairs"]]
    pairs=[(q,d) for q,d in pairs if a.survey or q["versions"][1]["source"]==d["candidate"]]
    require(pairs,"没有可试的建议。只有明确要求离线诊断时才用 --survey。")
    assets=trial_render.graphics(base,a.logo,a.card_layer)
    rh=rhythm.Rhythm(plan,demo_source.locate(local,plan,a.rhythm_demo),media)
    require(rh.summary(base["clips"])==base["rhythm"],"基准节奏或 Demo 版本不符。")
    dest=setup.checked(local/"exports")/("trial-"+uuid.uuid4().hex[:12])
    dest.mkdir()
    print("离线局部验证",dest,flush=True)
    result=dict(schema="cs2-trial/1",round=plan["round"],baseline=sb.digest(base),snapshot=sb.digest(snapshot),
                versions=sb.digest(report),survey=a.survey,preview=a.preview,applied=False,record_authorized=False,
                pairs=[],skipped=report["skipped"])
    edit.save(dest/"baseline.json",base)
    cache={}
    prepared=[]
    for n,(pair,d) in enumerate(pairs,1):
        ts.verify_pair(plan,board,local,media,base,pair,cache)
        candidate,item=trial_plan.build(plan,board,base,pair,local,rh,d)
        item.update(folder=f"pair-{n:02}",evidence=sb.digest(pair))
        folder=dest/item["folder"]
        folder.mkdir()
        edit.save(folder/"candidate.json",candidate)
        result["pairs"].append(item)
        prepared.append((folder,candidate,item))
    if a.preview:
        with tempfile.TemporaryDirectory(dir=dest,prefix="plates-") as temp:
            work=Path(temp)
            render_edit.compile_tools(work,["Sample","Titles","Card"])
            plates={}
            for folder,candidate,item in prepared:
                for label,tl in (("A",base),("B",candidate)):
                    print(folder.name,item["shot"],label,flush=True)
                    data=trial_render.run(media,work,plates,tl,item["area"],assets,folder/(label+".mp4"))
                    edit.save(folder/(label+".json"),data)
    verify()
    cache={}
    for pair,_ in pairs:
        ts.verify_pair(plan,board,local,media,base,pair,cache)
    edit.save(dest/"trial.json",result)
    return dest


if __name__=="__main__":
    try:
        folder=run(parse())
        import trial_qc
        trial_qc.finish(folder)
    except version_pairs.FAILURES as exc:
        sys.exit("局部验证未完成，未更改选片。"+str(exc))
