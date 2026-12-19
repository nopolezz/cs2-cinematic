"""03-3-E1/E2/E3. Explicit baselines, conservative recommendations and undo."""
import argparse
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import consistency
import edit
import probes
import setup_env as setup
import shot_sanity
import projection_run
import storyboard as sb
import selection_policy
from selection_store import Store
import version_pairs
from cutlist import require


def registry(local,plan,board,sandbox=None):
    root=local
    if sandbox is not None:
        require(re.fullmatch("[a-z0-9][a-z0-9_-]{0,45}",sandbox),"请指定简单的离线测试编号。")
        root=setup.checked(setup.checked(local/"selection-tests")/("test-"+sandbox))
    key=sb.digest([sb.digest(plan),board["digest"]])
    return Store(setup.checked(root/"selections")/key,key)


def pins(tl):
    result={}
    for c in tl["clips"]:
        # A legacy shot can span several folders. Never fill it with an unrelated new take.
        name=None if c["legacy"] else c["source"]
        require(result.setdefault(c["shot"],name)==name,"同一分镜包含多个非归档版本。")
    return result


def inventory(tl,sources,local):
    cache={}
    inventory=[]
    for c in tl["clips"]:
        found=[s for s in sources.get(c["shot"],[]) if s["label"]==c["source"]
               and s["origin"]==c["origin"] and s["fps"]==c["fps"] and s["usable"]>=c["first"]+c["count"]
               and ("lo" in s)==c["legacy"] and Path(s["path"]).resolve()==Path(c["path"]).resolve()
               and ("lo" not in s or s["lo"]-1<=c["lo"]<c["hi"]<=s["hi"]+1)]
        require(found,"固定原片不可用，未改用其他版本。"+c["shot"]+" "+c["source"])
        folder=Path(found[0]["path"])
        if folder not in cache:
            cache[folder]=version_pairs.fingerprints(folder)
        inventory.append(dict(media=cache[folder],record_digest=sb.digest(consistency.record_for(local,c))))
    return inventory


def capture(key,plan,board,tl,local,media,library,protected):
    require(board["stage"]=="review" and tl.get("rhythm") and tl.get("finish")=="opencl-1"
            and tl.get("quality_profile")=="cinematic-v3","需采用当前终版分镜及完整精修时间线。")
    require(set(protected)<={c["shot"] for c in tl["clips"]},"保护清单包含未入剪的分镜。")
    sources=edit.collect(plan,local,media,library,pins(tl))
    assets=inventory(tl,sources,local)
    report=shot_sanity.build(plan,board,tl,local)
    require(report["status"]!="error","时间线、机位或击杀保护检查未通过。")
    return dict(schema="cs2-snapshot/1",key=key,timeline=tl,media=assets,protected=sorted(set(protected)))


def check_media(snapshot,local,sources):
    current=inventory(snapshot["timeline"],sources,local)
    for i,(expected,actual) in enumerate(zip(snapshot["media"],current,strict=True)):
        c=snapshot["timeline"]["clips"][i]
        require(expected==actual,"固定素材或录制记录变化，请核对 "+c["shot"]+" "+c["source"])
    return True


def check_timeline(snapshot,result,full=False):
    old=snapshot["timeline"]
    actual=consistency.normalized(result)
    require(len(actual["clips"])==len(old["clips"]),"固定时间线的片段数量发生变化。")
    for c,d in zip(old["clips"],actual["clips"]):
        fields=("shot","source","origin","fps","first","count","a","b","lo","hi","hits","moments","edges","post")
        require(all(c.get(k)==d.get(k) for k in fields),"固定时间线的区间或后期参数有变化。"+c["shot"])
    if full:
        # "replaced" describes the command that produced the snapshot, not an edit parameter.
        def contents(t):
            return {k:v for k,v in t.items() if k!="replaced"}
        require(contents(actual)==contents(old),"固定工程的变速、声音、卡面或精修配置有变化，请核对原有参数。")


def active(local,plan,board):
    if board is None:
        return None
    entry=registry(local,plan,board).current()
    if entry is None:
        return None
    state,snapshot=entry
    require(snapshot is not None,"选片基准未建立成功，请先恢复或重新固定。")
    print("固定选片",state["active"]["id"],flush=True)
    return snapshot


def verify_pair(plan,board,local,media,tl,pair,cache):
    c=tl["clips"][pair["index"]-1]
    s=next(x for x in plan["shots"] if x["id"]==c["shot"])
    d=next(x for x in board["shots"] if x["id"]==c["shot"])
    v=pair["versions"][1]
    src=version_pairs.candidate(plan,s,v["source"],local,media)
    folder=Path(src["path"])
    if folder not in cache:
        cache[folder]=version_pairs.fingerprints(folder)
    rec=consistency.record_for(local,dict(legacy=False,source=v["source"]))
    clock=version_pairs.map_time(c,src,s)
    def digest_keys(clip):
        _,keys=projection_run.evidence(local,plan,s,clip)
        return sb.digest(keys) if keys else None
    candidate_clip=dict(c,path=src["path"],source=v["source"],origin=src["origin"],fps=src["fps"],
                        first=clock["first"],count=clock["count"],legacy=False)
    require(cache[folder]==v["media"] and sb.digest(rec)==v["record_digest"]
            and clock==pair["clock"] and v["first"]==clock["first"] and v["count"]==clock["count"]
            and (v["origin"],v["fps"])==(src["origin"],src["fps"])
            and digest_keys(c)==pair["versions"][0].get("keys_digest")
            and digest_keys(candidate_clip)==v.get("keys_digest")
            and consistency.camera_status(plan,s,d,rec)[0]==v["camera"],"候选素材或时钟已改变，请重做对比。")
    for z in pair["versions"]:
        require(z["id"]==sb.digest({k:z[k] for k in ("source","record_digest","media","first","count")}),
                "素材版本摘要不一致。")


def parse(argv=None):
    p=argparse.ArgumentParser(allow_abbrev=False,description="固定已确认版本、建议选片或回退。不会启动游戏或渲染。")
    p.add_argument("action",choices=("init","recommend","status","approve","rollback"))
    p.add_argument("plan",type=Path)
    p.add_argument("--storyboard",required=True,type=Path)
    p.add_argument("--timeline",type=Path)
    p.add_argument("--versions",type=Path)
    p.add_argument("--library",type=Path)
    p.add_argument("--protect",nargs="+")
    p.add_argument("--sandbox")
    p.add_argument("--expect")
    return p.parse_args(argv)


def run(a):
    local=setup.owned(setup.ROOT)
    plan,board=sb.read(a.plan),sb.read(a.storyboard)
    sb.check(plan,board)
    store=registry(local,plan,board,a.sandbox)
    entry=store.current()
    current,old=entry if entry else (None,None)
    head=current["head"] if current else None
    if a.action=="status":
        print("选片库",store.root,"当前操作",head,"采用",current and current["active"],
              "用户保护",old and old["protected"],"可回退",len(current["undo"]) if current else 0)
        return
    require((a.action in ("init","approve"))==bool(a.timeline) and
            (a.action=="recommend")==bool(a.versions) and (not a.protect or a.timeline),"请核对选片操作与输入文件。")
    require(not old if a.action=="init" else old is not None,"需要有效基准，禁止重复初始化。")
    if a.action in ("approve","rollback"):
        require(a.expect==head,"请先查看当前操作编号，以免覆盖较新的选片。")
    media,_,reason=probes.media(setup.settings(local),setup.ROOT)
    require(media,reason)
    def verify(snapshot):
        tl=snapshot["timeline"]
        return check_media(snapshot,local,edit.collect(plan,local,media,a.library,pins(tl)))
    snap=None
    detail=dict(operation=a.action,record_authorized=False)
    if a.timeline:
        tl=sb.read(a.timeline)
        protected=a.protect or (old["protected"] if old else [])
        snap=capture(store.key,plan,board,tl,local,media,a.library,protected)
        if old:
            before=old["timeline"]
            require(all(before[k]==tl[k] for k in ("frames","fps","kills","overlays","shutter","quality_profile"))
                    and len(before["clips"])==len(tl["clips"]) and all(
                        all(x[k]==y[k] for k in ("a","b","shot","kind","hits","moments","post"))
                        for x,y in zip(before["clips"],tl["clips"])),
                    "批准选片不能改动原分镜的切点、击杀帧、后期参数或包装。")
            for sid in old["protected"]:
                def locked(x):
                    return [(c,m) for c,m in zip(x["timeline"]["clips"],x["media"],strict=True) if c["shot"]==sid]
                require(sid in protected and locked(old)==locked(snap),"禁止改动用户指定的版本。"+sid)
        detail.update(timeline=sb.digest(tl),protected=snap["protected"])
    if a.action=="recommend":
        report=sb.read(a.versions)
        comparison=sb.read(a.versions.with_name("comparison.json"))
        detail=selection_policy.decide(old,board,report,comparison)
        cache={}
        for pair in report["pairs"]:
            verify_pair(plan,board,local,media,old["timeline"],pair,cache)
        print("选片建议",detail["counts"],"尚未替换。")
    new=store.update(head,snap,detail,verify,action=a.action)
    print("当前操作",new["head"],"采用",new["active"]["id"],"记录",store.root/new["head"]/"decision.json")


if __name__=="__main__":
    try:
        run(parse())
    except version_pairs.FAILURES as exc:
        sys.exit("选片操作未完成。"+str(exc))
