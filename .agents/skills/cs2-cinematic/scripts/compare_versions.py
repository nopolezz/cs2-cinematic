"""03-3-A/B. Offline technical evidence only, never reselection or capture."""
from pathlib import Path
import sys
import argparse
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parent))
import edit
import navmesh
import probes
import setup_env as setup
import storyboard
import version_pairs
import version_probe
from cutlist import require


def parse(argv=None):
    p=argparse.ArgumentParser(allow_abbrev=False,description="只比较当前原片和同工程历史实录版本")
    p.add_argument("plan",type=Path)
    for name in ("storyboard","timeline","repair","library"):
        p.add_argument("--"+name,type=Path,required=name!="library")
    return p.parse_args(argv)


def measure(args):
    local=setup.owned(setup.ROOT)
    cfg=setup.settings(local)
    media,_,reason=probes.media(cfg,setup.ROOT)
    require(media,reason)
    plan,board,tl,repair=map(storyboard.read,(args.plan,args.storyboard,args.timeline,args.repair))
    inventory,pairs,skipped=version_pairs.pairs(plan,board,tl,repair,local,media,args.library)
    floor,msg=navmesh.load(probes.locations(setup.ROOT,cfg)["cs2"],plan["map"])
    report=dict(schema="cs2-versions/1",round=plan["round"],sha256=plan["sha256"],storyboard=board["digest"],
                timeline=storyboard.digest(tl),repair=storyboard.digest(repair),plan=storyboard.digest(plan),
                offline_only=True,applied=False,record_authorized=False,output_fps=tl["fps"],
                inventory=inventory,pairs=[],skipped=skipped,navigation=msg)
    dest=setup.checked(local/"exports")/("compare-"+uuid.uuid4().hex[:12])
    dest.mkdir()
    for n,pair in enumerate(pairs,1):
        i,a,b,*_=pair
        print("实录对比",n,"/",len(pairs),a["shot"],a["source"],b["source"],flush=True)
        sub=dest/f"pair-{n:03}"
        sub.mkdir()
        try:
            entry=version_probe.facts(media,local,plan,board,pair,floor,msg,sub)
        except version_pairs.FAILURES as exc:
            print("本组证据不可用",str(exc)[:280],flush=True)
            skipped.append(dict(index=i,shot=a["shot"],source=b["source"],reason=str(exc)[:280]))
            continue
        report["pairs"].append(entry)
    require(len(report["pairs"])+len(skipped)==sum(len(c["alternatives"]) for c in inventory),"漏检历史版本。")
    edit.save(dest/"versions.json",report)
    return dest,report


def finish(dest,report):
    import version_score,version_view
    result=version_score.compare(report)
    edit.save(dest/"comparison.json",result)
    setup.commit(dest/"index.html",version_view.page(report,result))
    print("离线对比",dest/"index.html",flush=True)


if __name__=="__main__":
    try:
        finish(*measure(parse()))
    except version_pairs.FAILURES as exc:
        sys.exit("离线对比未完成。"+str(exc))
