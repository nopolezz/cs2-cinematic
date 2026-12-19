"""E1: technical proposals only. No winning a vote on style or on file date."""
from collections import Counter,defaultdict
import storyboard as sb
import version_score
from cutlist import require


def classify(a,b,row,choice,locked,multiple):
    old,new=row["results"]
    if locked:
        return "locked","用户指定版本，保持不变。"
    if new["blocked"]:
        return "reject","候选存在硬性冲突。"
    if not old["blocked"]:
        return ("check","原片只有待复核线索，不能仅凭指标更换。") if row["status"] in (
            "review","limited","risk_a") else ("keep","原片没有确认的技术错误。")
    if multiple:
        return "check","同一原片或分镜关联多段，需整组验证。"
    if choice.get("protection") or choice["kind"]=="pov":
        return "check","关键交火或主视角，保留动作组与原声。"
    same=bool(a.get("keys_digest")) and a["keys_digest"]==b.get("keys_digest")
    if b["camera"]!="match" and not (same and b["camera"]=="different"):
        return "check","候选实录机位缺少依据或与分镜不同。"
    if choice.get("locks") and not same:
        return "check","改变了带有创意约束的机位，需确认。"
    if (b["qc"]["status"]!="pass" or any(e["level"] in ("priority","review") for e in b["events"])
            or any(e["severity"]!="context" for e in b["qc"]["issues"])):
        return "check","候选仍有未排除的问题。"
    if any(e["level"]=="uncertain" and not (same and e["kind"]=="geometry"
           and e["reasons"] in (["outside_track"],["held"])) for e in b["events"]):
        return "check","候选证据不完整。"
    if (any(new["risk"][k] is None for k in ("quality","audio","subject","motion","framing"))
            or (old["risk"].get("event") is not None and new["risk"].get("event") is None)
            or row["common_weight"]<60 or any(x>0 for x in row["delta"].values())
            or new["risk"]["framing"]>0):
        return "check","可比证据不足或存在退化。"
    if a["fps"]!=b["fps"] or a["count"]!=b["count"]:
        return "check","原片采样或时长变化。"
    return "propose","原片硬性问题在候选区间消失，等待整体验证。"


def decide(snapshot,board,versions,comparison):
    tl=snapshot["timeline"]
    require(versions["timeline"]==sb.digest(tl) and versions["plan"]==board["plan_digest"]
            and tl["storyboard"]["digest"]==board["digest"]==versions["storyboard"]
            and versions["round"]==tl["round"] and versions["sha256"]==tl["sha256"]
            and comparison==version_score.compare(versions),"对比报告与当前版本或技术指标不一致。")
    inv=versions["inventory"]
    require(len(inv)==len(tl["clips"])==len(snapshot["media"]),"原片清单不完整。")
    choices={s["id"]:s for s in board["shots"]}
    groups=defaultdict(list)
    seen=set()
    for pair,row in zip(versions["pairs"],comparison["rows"],strict=True):
        idx=pair["index"]
        require(1<=idx<=len(inv),"片段序号越界。")
        a,b=pair["versions"]
        c=tl["clips"][idx-1]
        require((idx,b["source"]) not in seen and b["source"]!=a["source"]
                and all(a[k]==c[k] for k in ("source","origin","first","count","fps"))
                and all(pair[k]==c[k] for k in ("shot","kind","a","b","lo","hi"))
                and a["media"]==snapshot["media"][idx-1]["media"]
                and a["record_digest"]==snapshot["media"][idx-1]["record_digest"],
                "比较所用的原片与快照不一致。")
        require(pair["clock"]["frames"] and len(pair["clock"]["frames"])==c["n"]
                and all(key in pair["clock"] for key in ("events","edge_ms","max_center_ms")),
                "缺少完整的候选帧映射。")
        seen.add((idx,b["source"]))
        groups[idx].append((pair,row))
    uses=Counter(x["source"] for x in tl["clips"])
    shots=Counter(x["shot"] for x in tl["clips"])
    result=[]
    for i,(item,c) in enumerate(zip(inv,tl["clips"]),1):
        require(item["index"]==i and all(c[k]==item[k] for k in
                ("shot","kind","source","origin","first","count","fps","a","b")),"当前选片与对比清单不同。")
        sid=c["shot"]
        locked=sid in snapshot["protected"]
        tests=[]
        ranks=[]
        faults=None
        for pair,row in groups[i]:
            a,b=pair["versions"]
            problems=row["results"][0]["blocked"]
            require(faults is None or problems==faults,"同一原版的硬性检查结果冲突。")
            faults=problems
            action,why=classify(a,b,row,choices[sid],locked,uses[c["source"]]>1 or shots[sid]>1)
            tests.append(dict(source=b["source"],id=b["id"],action=action,why=why,
                              blocked=row["results"][1]["blocked"]))
            if action=="propose":
                ranks.append((a["keys_digest"]!=b["keys_digest"],
                              max(map(abs,pair["clock"]["edge_ms"])),pair["clock"]["max_center_ms"],b["source"]))
        failed=[s["source"] for s in versions["skipped"] if s["index"]==i]
        require(Counter(item["alternatives"])==Counter(failed+[t["source"] for t in tests]),
                "备选清单与实测数量不符。")
        pick=None
        if locked:
            action="locked"
        elif ranks:
            pick=min(ranks)[-1]
            action="propose"
        elif failed or any(x["action"]=="check" for x in tests):
            action="check"
        elif faults:
            action="need_source"
        else:
            action="keep" if tests else "unpaired"
        result.append(dict(index=i,shot=sid,current=c["source"],action=action,candidate=pick,
                           original_faults=faults,tests=tests,skipped=failed))
    return dict(schema="cs2-selection-decision/1",snapshot=sb.digest(snapshot),comparison=sb.digest(comparison),
                applied=False,record_authorized=False,clips=result,counts=dict(Counter(x["action"] for x in result)))
