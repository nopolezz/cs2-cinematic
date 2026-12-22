"""03-D. Review notes, opt-in defaults and short, version-bound sign-offs. Offline only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from demo_index import need
import feedback_evidence as evidence
import lessons
import problem_library
import project
import setup_env as setup
import storyboard as sb
import technique_library


def previous(state,change):
    """Several changes can refer to the same screening. Never borrow a later export."""
    for event in reversed(state["history"][:int(change[1:])]):
        old=event.get("previous",{})
        if old.get("review") or old.get("delivery"):
            return old.get("review") or old["delivery"]
        if event["action"] not in {"change","note","resolve","ideas"}:
            break
    return None


def record(state,data,note,*,target="all",kind=None,technique=None,rule=None,scope="one",
           policy=None,when=None,change=None,at=None,kill=None,auto=False,films=None):
    guessed=lessons.classify(note)
    if guessed is None:
        return None
    note=note.strip()
    need(not (kind=="praise" and guessed in ("fault","refine") and re.search(
        "不认可|不好|不喜欢|不满意|不同步|不自然|穿模|遮挡",note)),"请核对意见的实际方向。")
    kind=kind or guessed
    need(kind in lessons.KINDS and scope in lessons.SCOPES and policy in lessons.POLICIES|{None},
         "请核对反馈类别、范围和处理方式。")
    catalog=technique_library.catalog()
    need(not technique or technique in catalog["parts"] or technique in catalog["recipes"],"未知手法。")
    need(not rule or rule in problem_library.rules(catalog),"未知问题编号。")
    need(when is None or when in lessons.TAGS,"未知事件条件。")
    need(scope!="event" or when,"事件偏好需要对应事件。")
    need(policy in (None,"guide") or technique,"请注明对应手法。")
    if scope!="one":
        need(kind==guessed=="default" and policy and not auto,"只有明确长期要求才能设为偏好。")
        need(policy not in ("exclude","avoid") or re.search("别|不要|不再|避免|不想|少用|不用|禁用|取消|减少|排除",note),
             "请核对排除或减少使用的明确要求。")
        need(policy!="prefer" or not re.search("不要|不再|不想|少用|不用|禁用|避免|取消|减少|排除",note),
             "意见与偏好方向冲突。")
        need(policy!="exclude" or re.search("不再|不要|不用|禁用|排除|别用",note),"减少使用不能直接禁用。")
    elif kind=="default":
        kind="taste"   # the assistant must resolve scope and direction before applying
    ref=state["review"] or state["delivery"]
    revision=state["revision"]
    if change:
        event=next((h for h in state["history"] if h.get("change",{}).get("id")==change),None)
        need(event,"修改编号不存在。")
        base=event["change"]["target"]
        if target=="all":
            target=base
        need(base=="all" or base==target or target.startswith(base+"/"),"反馈超出该项修改范围。")
        revision=event["revision"]
        ref=previous(state,change)
    films={} if films is None else films
    sha=ref["sha256"] if ref else None
    if sha not in films:
        films[sha]=evidence.film(state,ref,current=not change)
    timeline=films[sha]
    clocks=re.findall(evidence.CLOCK,note)
    if timeline and at is None and kill is None and len(clocks)==1:
        at=re.search(evidence.CLOCK,note)[0]
    target,frame=evidence.locate(state,timeline,target,at,kill)
    scene=state["clips"][target.split("/")[0]]["map"] if target!="all" else None
    need(scope!="map" or scene,"地图偏好需要具体片段。")
    key="F-"+sb.digest([state["id"],change or sha,target,frame,kind,scope,policy,technique,rule,
                       when,note,auto])[:16]
    if key not in data["records"]:
        data["records"][key]=dict(id=key,project=state["id"],revision=revision,mode=state["workflow"]["mode"],
            target=target,frame=frame,change=change,kind=kind,scope=scope,map=scene,when=when,
            technique=technique,rule=rule,policy=policy,note=note,auto=auto,
            before=evidence.snapshot(state,ref,timeline,target))
    return key


def adopt(data,key,note):
    """An explicit decision can arrive long after a project's media have been archived."""
    proposal=next((p for p in lessons.suggestions(data) if p["id"]==key),None)
    need(proposal,"这条建议已失效或已有偏好。")
    # A preference decision has no film, shot or approval evidence of its own.
    state=dict(id=None,revision=None,workflow=dict(mode=proposal["mode"]),review=None,delivery=None)
    saved=record(state,data,note,kind="default",scope="mode",technique=proposal["technique"],
                 when=proposal["when"],policy=proposal["policy"])
    need(saved,"需要明确的长期偏好。")
    need(any(r["id"]==saved for r in lessons.live(data)),"该偏好已停用，需要明确恢复。")
    return dict(id=saved,adopted=key)


def sync(state,data):
    done={r["change"] for r in data["records"].values() if r["project"]==state["id"]}
    added=[]
    retry=[]
    films={}
    for h in state["history"]:
        c=h.get("change")
        if not c or c["id"] in done:
            continue
        try:
            k=record(state,data,c["text"],change=c["id"],auto=True,films=films)
            if k:
                added.append(k)
        except (ValueError,KeyError,OSError,TypeError,IndexError,StopIteration):
            retry.append(c["id"])
    return dict(added=added,retry=retry)


def signed(state,delivery=None):
    need(not state["changes"],"仍有待复核的修改。")
    if delivery is not None:
        ref=state["delivery"]
        need(not state["review"] and not state["workflow"]["review"] and ref and
             delivery==ref["sha256"],"该确认与本次直接交付不符。")
        return ref
    ref=state["review"]
    need(ref and state["approved_cut"]==ref["sha256"],"需要先确认本版成片。")
    return ref


def finish(state,data,*,delivery=None,verify=None,comment=None):
    ref=signed(state,delivery)
    digest=ref["sha256"]
    key=state["id"]+"-"+digest
    entries={r["id"]:r for r in lessons.live(data) if r["project"]==state["id"]}
    if verify:
        need(verify in entries and comment and lessons.classify(comment)=="praise" and
             not re.search(r"[?？]|不满意|不认可|不太|没有很|不是很|没那么|还差|一般般",comment),
             "请提供对当前具体效果的明确认可。")
    known=data["finals"].get(key,{}).get("records",{})
    todo={k:r for k,r in entries.items() if k not in known or (k==verify and known[k]["verified"]!=comment)}
    if not todo:
        return {}
    timeline=evidence.film(state,ref)
    old=lessons.suggestions(data)
    proofs={}
    for k,r in todo.items():
        after=evidence.snapshot(state,ref,timeline,r["target"])
        proofs[k]=evidence.outcome(r,after,comment if k==verify else None)
    data["finals"][key]=dict(project=state["id"],movie=digest,revision=state["revision"],records={**known,**proofs})
    pending=[x for x in lessons.suggestions(data) if x["id"] not in {v["id"] for v in old}]
    result=dict(compared=sum(bool(p["diff"]) for p in proofs.values()),
                verified=sum(p["level"]==4 for p in proofs.values()),
                preferences=[k for k,r in todo.items() if r["scope"]!="one"],pending=pending)
    return result if any(result.values()) else {}


def reconcile(state,store=None,**kwargs):
    if not kwargs and not any(h.get("change") for h in state["history"]) and not lessons.path(store).exists():
        return {}
    with lessons.edit(store) as data:
        updates=sync(state,data)
        if state["approved_cut"] or kwargs:
            updates.update(finish(state,data,**kwargs))
        return {k:v for k,v in updates.items() if v}


def details(data,key):
    need(key in data["records"],"未知反馈。")
    return dict(record=data["records"][key],active=any(r["id"]==key for r in lessons.live(data)),
                results=[f["records"][key] for f in data["finals"].values() if key in f["records"]])


def run(argv=None,root=setup.ROOT):
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="cmd",required=True)
    status=commands.add_parser("status")
    status.add_argument("--mode",choices=list("ABC"))
    status.add_argument("--map")
    for cmd in ("show","disable","restore"):
        commands.add_parser(cmd).add_argument("key")
    decision=commands.add_parser("adopt")
    decision.add_argument("key")
    decision.add_argument("--note",required=True)
    for cmd in ("sync","add","finish","verify"):
        sub=commands.add_parser(cmd)
        sub.add_argument("id")
        sub.add_argument("--expect",required=True,type=int)
        if cmd=="add":
            sub.add_argument("--note",required=True)
            sub.add_argument("--target",default="all")
            for k in ("at","technique","rule","change"):
                sub.add_argument("--"+k)
            sub.add_argument("--kill",type=int)
            sub.add_argument("--scope",choices=sorted(lessons.SCOPES),default="one")
            sub.add_argument("--kind",choices=sorted(lessons.KINDS))
            sub.add_argument("--policy",choices=sorted(lessons.POLICIES))
            sub.add_argument("--when",choices=sorted(lessons.TAGS))
        if cmd in ("finish","verify"):
            sub.add_argument("--confirmed-delivery",dest="delivery")
        if cmd=="verify":
            sub.add_argument("key")
            sub.add_argument("--comment",required=True)
    for sub in commands.choices.values():
        sub.add_argument("--store",type=Path)
    args=parser.parse_args(argv)
    store=args.store
    if args.cmd=="status":
        data=lessons.load(store)
        items=lessons.live(data)
        return dict(total=len(data["records"]),active=len(items),recent=[r["id"] for r in items[-5:]],
                    defaults=lessons.active(data,args.mode,args.map) if args.mode else
                    [r["id"] for r in items if r["scope"]!="one"],pending=lessons.suggestions(data))
    if args.cmd=="show":
        return details(lessons.load(store),args.key)
    if args.cmd=="adopt":
        with lessons.edit(store) as data:
            return adopt(data,args.key,args.note)
    if args.cmd in ("disable","restore"):
        with lessons.edit(store) as data:
            return lessons.toggle(data,args.key,args.cmd=="restore")
    with project.locked(root,args.id,args.expect) as (_,state):
        if args.cmd=="sync":
            return reconcile(state,store)
        with lessons.edit(store) as data:
            if args.cmd=="add":
                options={k:v for k,v in vars(args).items() if k not in ("id","store","expect","cmd")}
                key=record(state,data,**options)
                return dict(id=key,scope=data["records"][key]["scope"]) if key else dict(skipped=True)
            return finish(state,data,delivery=args.delivery,verify=getattr(args,"key",None),
                          comment=getattr(args,"comment",None))


if __name__=="__main__":
    try:
        print(json.dumps(run(),ensure_ascii=False,allow_nan=False))
    except (OSError,ValueError,KeyError,TypeError,IndexError,StopIteration,AttributeError) as exc:
        sys.exit("反馈未更新，请核对本版记录。"+str(exc))
