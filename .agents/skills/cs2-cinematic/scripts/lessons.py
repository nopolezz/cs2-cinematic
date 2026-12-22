"""Private, reversible learning records. No project mutation, model training or media storage."""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
import json
import re

import archive
from demo_index import need
import movie_cache
import setup_env as setup
import storyboard as sb
import technique_library


SCHEMA="cs2-lessons/1"
KINDS={"fault","refine","idea","praise","taste","default"}
POLICIES={"prefer","avoid","exclude","guide"}
SCOPES={"one","mode","map","event","global"}
TAGS={"kill","single","quick","head","all_heads","long_head","same_weapon","sniper","trade","death",
      "arrival","ally_fall","flash_low","objective","point","reverse","switch",
      "thrusmoke","penetrated","attackerblind","noscope","last","release","clutch","gap","long_gap",
      "landing","blind","utility","bomb","defuse","approach","shoulder","runner","title_requested"}
LONG=r"以后|今后|往后|一律|每次|长期|默认|所有作品|所有视频|下次也"
LOCAL=r"仅这|仅限|只在本|只在这|只对这|这次|本次|本片|本期|这部|这期|这个项目|先这样|暂时|不确定|考虑|也许|[?？]|不要记|别记|不必记|不要.*默认|不作为|不用.*默认"
GENERIC=r"(?:可以|嗯|行|好|好的|继续|推进|下一步|开始|没问题|收到|通过|就这样|先这样|满意|确认|这版|这次|整体|还|很|挺|比较|效果|不错|了|吧|的|我|先|暂时|一下|[，。、！! ,])*"


def classify(text):
    """A conservative fallback for the assistant's own short, single-subject note."""
    need(isinstance(text,str) and 0<len(text.strip())<=500,"反馈请只保留一项简短的剪辑意见。")
    if (re.fullmatch(GENERIC,text.strip()) or
            re.search(r"允许|授权|启动游戏|启动客户端|补拍.{0,4}条|登录|密码|验证码|https?://|[a-zA-Z]:[\\/]|[\r\n]|别记录|不要记录|别保存|不保存|不用记|不要记|别记住|不想保存",text)
            or re.fullmatch(r"(?:这版|整个|整部|整片|全片|视频|整体|我|的|效果|成片|已经|基本|还|很|非常|挺|比较|看着|满意|好|可以|不错|通过|了|[!！。 ，,])+",text)):
        return None
    if re.search(LONG,text) and not re.search(LOCAL,text):
        return "default"
    for kind,pattern in (
        ("fault","穿模|穿墙|遮挡|挡住|撕裂|不同步|错位|失声|没声音|拖音|卡顿|漏掉|错误"),
        ("idea","想法|构想|能不能|尝试|不妨|可不可以|如果能"),
        ("taste","偏好|喜欢|倾向|不想|不需要|不太想|不满意|更希望"),
        ("refine","生硬|僵硬|太快|太慢|不够|不要|不自然|不太|不好|不认可|不是很|没有很|希望|调整|太长|多余|改成|但是|不过"),
        ("praise","不错|很好|特别好|非常好|很自然|满意|认可|好看|漂亮|很棒|很流畅|很丝滑|舒服多了")):
        if re.search(pattern,text):
            return kind
    return "refine"


def path(store=None):
    return archive.plain(technique_library.folder(store).parent/"用户反馈"/"学习记录.json")


def empty():
    return dict(schema=SCHEMA,records={},decisions=[],finals={})


def load(store=None):
    dest=path(store)
    if not dest.exists():
        return empty()
    archive.stamp(dest)
    d=sb.read(dest)
    seal=d.pop("seal",None)
    need(d.get("schema")==SCHEMA and seal==sb.digest(d),"学习记录已变化，未覆盖或应用。")
    for key,r in d["records"].items():
        need(key==r["id"] and r["kind"] in KINDS and r["scope"] in SCOPES and
             r["policy"] in POLICIES|{None} and r["mode"] in ("A","B","C"),"反馈记录格式异常。")
    return d


@contextmanager
def edit(store=None):
    dest=path(store)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with movie_cache.writer(dest.parent):
        data=load(store)
        old=sb.digest(data)
        yield data
        if old!=sb.digest(data):
            need(old==sb.digest(load(store)),"学习记录刚被修改，请重读后再试。")
            setup.commit(dest,json.dumps(dict(data,seal=sb.digest(data)),ensure_ascii=False,
                                         allow_nan=False,indent=2))


def live(data):
    enabled={x["id"]:x["enabled"] for x in data["decisions"]}
    rows=[v for k,v in data["records"].items() if enabled.get(k,True)]
    enriched={(r["project"],r["change"]) for r in rows if r.get("change") and not r.get("auto")}
    return [r for r in rows if not r.get("auto") or (r["project"],r["change"]) not in enriched]


def toggle(data,key,on):
    need(key in data["records"],"没有该反馈编号。")
    if {x["id"]:x["enabled"] for x in data["decisions"]}.get(key,True)!=on:
        data["decisions"].append(dict(id=key,enabled=on))
    return dict(id=key,enabled=on)


def active(data,mode,scene=None):
    """Only a direct instruction has policy weight. Approved examples remain advisory."""
    policies={}
    for r in live(data):
        if not r["policy"] or r["scope"]=="one":
            continue
        if r["scope"]=="mode" and r["mode"]!=mode:
            continue
        if r["scope"]=="map" and r["map"]!=scene:
            continue
        key=(r["scope"],r["technique"],r["when"],r["id"] if r["policy"]=="guide" else None)
        policies[key]={k:r[k] for k in ("id","scope","technique","policy","when","note")}
    return list(policies.values())


def suggestions(data):
    """Count each confirmed project once. A retake or another export is not a vote."""
    accepted={k for v in data["finals"].values() for k in v["records"]}
    votes=defaultdict(lambda:defaultdict(set))
    for r in live(data):
        if (r["id"] not in accepted or r["scope"]!="one" or r["kind"] not in ("praise","taste")
                or not r["technique"] or r["policy"] not in ("prefer","avoid")
                or re.search(LOCAL,r["note"])):
            continue
        votes[(r["mode"],r["technique"],r["when"])][r["project"]].add(r["policy"])
    out=[]
    for (mode,tech,when),projects in votes.items():
        directions=set().union(*projects.values())
        if len(projects)<2 or len(directions)!=1:
            continue
        if any(x["technique"]==tech and x["when"] in (None,when) for x in active(data,mode)):
            continue
        out.append(dict(mode=mode,technique=tech,when=when,policy=next(iter(directions)),
                        projects=len(projects),status="pending",id="P-"+sb.digest([mode,tech,when,sorted(directions)])[:12]))
    return out


def view(data,mode,scene):
    """Compact overlay for both libraries. A historical failure never becomes a live risk."""
    records={r["id"]:r for r in live(data)}
    instances={}
    for final in data["finals"].values():
        for k,proof in final["records"].items():
            x=records.get(k)
            if not x or not x["technique"] or proof["level"]<3 or x["policy"] in ("avoid","exclude"):
                continue
            if x["map"] and x["map"]!=scene and x["scope"]=="map":
                continue
            instances[(x["project"],x["target"],x["technique"],x["rule"])]=dict(
                id=k,mode=x["mode"],map=x["map"],technique=x["technique"],rule=x["rule"],
                when=x["when"],level=proof["level"],evidence=proof.get("evidence"))
    return dict(policies=active(data,mode,scene),instances=list(instances.values()))


def apply(candidates,event,d,preferences,ctx,scene,mode):
    if not preferences:
        return
    order={"global":0,"mode":1,"map":2,"event":3}
    for c in candidates:
        k=c["id"]
        keys=set(d["recipes"][k]["steps"])|{k}
        def matches(r):
            return r["technique"] in keys and (not r["when"] or r["when"] in event["tags"])
        available=[r for r in preferences["policies"] if matches(r)]
        examples=[r for r in preferences["instances"] if matches(r)]
        examples.sort(key=lambda r:(r["map"]==scene,r["mode"]==mode,r["level"]),reverse=True)
        if examples:
            c["learned"]=[{f:r[f] for f in ("id","level","rule","evidence")} for r in examples[:2]]
        if not available or c["prefer"] or k in ctx.get("exclude",[]):
            continue
        # A broader part can be reused in many recipes. Cap the total bias, never stack votes.
        available.sort(key=lambda r:(order[r["scope"]],bool(r["when"]),r["technique"]==k))
        choices=[r for r in available if r["policy"]!="guide"]
        c["preferences"]=[r["id"] for r in available[-3:]]
        if choices:
            r=choices[-1]
            c["decision"]=r["id"]
            if r["policy"]=="exclude":
                c.setdefault("review","长期偏好排除本组合，保留基础交火和当前明确创意。")
            else:
                delta=6 if r["policy"]=="prefer" else -6
                c["bias"]=delta
                c["score"]=round(c["score"]+delta,2)
    if any("bias" in c for c in candidates):
        candidates.sort(key=lambda c:(not c["prefer"],-c["score"],c["id"]))


def linked(data,field,key):
    records={r["id"] for r in live(data) if r[field]==key}
    proofs={k:p for f in data["finals"].values() for k,p in f["records"].items()}
    return [dict(id=k,level=p["level"],evidence=p.get("evidence")) for k,p in proofs.items()
            if k in records][-5:]
