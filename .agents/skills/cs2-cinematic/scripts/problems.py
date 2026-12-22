"""03-C. Look up precautions and preserve selected offline QC evidence only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
import archive
import probes
import problem_library as library
import project_files
import setup_env as setup
import storyboard as sb
import technique_library
from demo_index import need


def read(path):
    return sb.read(project_files.safe_file(path))


def run(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="action",required=True)
    browse=commands.add_parser("list")
    browse.add_argument("--detail",action="store_true")
    show=commands.add_parser("show")
    show.add_argument("key")
    scan=commands.add_parser("review")
    scan.add_argument("plan",type=Path)
    scan.add_argument("--storyboard",type=Path,required=True)
    scan.add_argument("--review",type=Path,required=True)
    scan.add_argument("--observations",type=Path)
    scan.add_argument("--keep",help="只保存本版已复核的一条代表样例，使用 selection 编号。")
    for cmd in (browse,show,scan):
        cmd.add_argument("--store",type=Path)
    args=parser.parse_args(argv)
    book=library.rules(technique_library.catalog())
    history=library.load(args.store,technique_library.load(args.store),book)
    if args.action=="list":
        result=library.summary(book,history)
        if args.detail:
            import problem_samples as samples
            result.update(rules_by_id={k:[v["priority"],v["title"]] for k,v in book.items()},
                          cases_by_id={c["id"]:[c["rule"],c["level"],c["symptom"]] for c in history["cases"]},
                          media_bytes=samples.usage(archive.plain(library.folder(args.store)/"反面素材")))
        return result
    if args.action=="show":
        if args.key in book:
            import lessons
            result=dict(rule=book[args.key],cases=[x["id"] for x in history["cases"] if x["rule"]==args.key])
            related=lessons.linked(lessons.load(args.store),"rule",args.key)
            return dict(result,feedback=related) if related else result
        case=next((x for x in history["cases"] if x["id"]==args.key),None)
        need(case,"未知案例或规则。")
        return dict(case=case,rule=book[case["rule"]])
    import problem_samples as samples
    plan,board=read(args.plan),read(args.storyboard)
    review=read(args.review)
    motion=read(args.review.with_name("motion.json"))
    observations=read(args.observations) if args.observations else None
    result=samples.review_cases(plan,board,review,motion,observations)
    if args.keep is None:
        return result
    item=next((v for v in result["confirmed"] if v["selection"]==args.keep),None)
    need(item and item["kind"]!="text","仅能指定本版已复核且可摘录的原片问题。")
    local=setup.owned(setup.ROOT)
    need(not archive.plain(local/"guard"/"pending.json").exists(),"存在待恢复会话。")
    files,stamps,count=samples.inspect_source(local,plan,board,review,motion,item)
    media,_,reason=probes.media(setup.settings(local),setup.ROOT)
    need(media,reason)
    return samples.persist(args.store,media,item,files,stamps,count,result["review"])


if __name__=="__main__":
    try:
        print(json.dumps(run(),ensure_ascii=False,allow_nan=False))
    except (OSError,ValueError,TypeError,KeyError,IndexError,subprocess.SubprocessError) as exc:
        sys.exit("问题库操作未完成。"+str(exc))
