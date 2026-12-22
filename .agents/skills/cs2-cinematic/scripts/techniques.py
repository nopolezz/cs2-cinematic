"""Offline library lookup, archive indexing and event-to-storyboard recommendations."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile

if __name__ == "__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
import archive
import lessons
import navmesh
import probes
import problem_library as problems
import project_files
import setup_env as setup
import storyboard as sb
import technique_library as library
import technique_match as matcher
import workflow
from demo_index import need


def save(out,board,report):
    """Save the board and reasons together. An existing result is immutable."""
    need(report["board_digest"]==board["digest"],"分镜与推荐记录不匹配。")
    root=archive.plain(Path(out))
    root.mkdir(parents=True,exist_ok=True)
    target=setup.checked(root/("selection-"+sb.digest(report)[:16]))
    with tempfile.TemporaryDirectory(dir=root) as td:
        folder=sb.save(Path(td),board,json_only=True)
        reasons="recommendations.json"
        (folder/reasons).write_text(json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2),
                                    encoding="utf-8")
        if target.exists():
            for name in ("storyboard.json",reasons):
                path=project_files.safe_file(target/name)
                need(path.read_bytes()==(folder/name).read_bytes(),"已有选镜记录已变动，未覆盖。")
        else:
            folder.rename(target)
    return target/"storyboard.json"


def read(value):
    return sb.read(project_files.safe_file(value)) if value is not None else None


def describe(d,index,key,parameters=False):
    item=d["recipes"].get(key) or d["parts"].get(key)
    need(item,"未知手法或组合。")
    return dict(id=key,**item,examples=library.examples(index,key,parameters=parameters),
                guidance=[d["parts"][k]["do"] for k in item.get("steps",[])])


def compact(row):
    result=dict(shots=row["shots"],slot=row["slot"],applied=row["applied"],
                options=[c["id"] for c in row["candidates"]])
    if row.get("reason"):
        result["reason"]=row["reason"]
    if "kills" in row:
        result["kills"]=row["kills"]
    if "seconds" in row:
        result["seconds"]=row["seconds"]
    checks=[(c["id"],x["code"],x["decision"]) for c in row["candidates"] for x in c.get("checks",[])]
    if checks:
        result["checks"]=checks
    return result


def run(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    cmds=parser.add_subparsers(dest="action",required=True)
    index=cmds.add_parser("index")
    index.add_argument("--master",action="append",required=True,type=Path)
    browse=cmds.add_parser("list")
    browse.add_argument("--detail",action="store_true")
    show=cmds.add_parser("show")
    show.add_argument("id")
    show.add_argument("--parameters",action="store_true")
    suggest=cmds.add_parser("suggest")
    suggest.add_argument("plan",type=Path)
    suggest.add_argument("--mode",choices=list(workflow.POLICIES),required=True)
    for arg in ("context","previous","brief","out","cs2"):
        suggest.add_argument("--"+arg,type=Path)
    suggest.add_argument("--review",action="store_true")
    suggest.add_argument("--detail",action="store_true")
    for cmd in (index,browse,show,suggest):
        cmd.add_argument("--store",type=Path)
    args=parser.parse_args(argv)
    d=library.catalog()
    if args.action=="index":
        return library.summary(d,library.build(args.store,args.master))
    data=library.load(args.store)
    if args.action=="list":
        result=library.summary(d,data)
        if args.detail:
            for key in ("parts","recipes"):
                result[key]={k:v["name"] for k,v in d[key].items()}
        return result
    if args.action=="show":
        result=describe(d,data,args.id,args.parameters)
        related=lessons.linked(lessons.load(args.store),"technique",args.id)
        return dict(result,feedback=related) if related else result
    plan=read(args.plan)
    cs2=args.cs2 or probes.locations(setup.ROOT,setup.settings(setup.owned(setup.ROOT)))["cs2"]
    floor,nav=navmesh.load(archive.plain(cs2) if cs2 else None,plan["map"])
    history=problems.load(args.store,data,problems.rules(d))
    personal=lessons.view(lessons.load(args.store),args.mode,plan["map"])
    board,report=matcher.suggest(plan,args.mode,context=read(args.context),brief=read(args.brief),history=history,
                                previous=read(args.previous),index=data,floor=floor,review=args.review,
                                preferences=personal)
    report["navigation"]=nav
    path=save(args.out,board,report) if args.out else None
    result=report if args.detail else dict(mode=args.mode,plan_digest=report["plan_digest"],
        active=report["active"],death_cut=report["death_cut"],alerts=report["prevention"]["alerts"],
        events=[compact(r) for r in report["events"]
            if r["slot"] not in ("replay","finish") or any(
                x["prefer"] or x.get("checks") or x["beat"]=="strong" or x["id"]=="rollcut" for x in r["candidates"])])
    if report.get("variations"):
        result["variations"]=report["variations"]
    if report.get("preferences"):
        result=dict(result,guidance=[p for p in personal["policies"] if p["id"] in report["preferences"]][-5:])
    return dict(result,storyboard=str(path) if path else None)


def main():
    try:
        print(json.dumps(run(),ensure_ascii=False,allow_nan=False))
    except (OSError,ValueError,KeyError,TypeError,IndexError) as exc:
        sys.exit("选镜未完成，需核对数据。"+str(exc))


if __name__=="__main__":
    main()
