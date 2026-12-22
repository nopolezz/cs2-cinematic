"""Portable prevention rules and private accounts of reviewed incidents. No media loading."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

import archive
import storyboard as sb
import technique_library as library
from demo_index import need


RULES=library.CATALOG.with_name("prevention.json")
FILE="问题索引.json"
SCHEMA="cs2-problems/1"
GROUPS={"运镜与机位","镜头运动","人称转换","分镜与叙事","节奏与变速","声音处理","视觉效果","游戏画面"}
LIMIT=2_000_000_000


def folder(store=None):
    return archive.plain(library.folder(store).parent/"反面问题库")


def rules(catalog):
    doc=sb.read(RULES)
    need(doc["schema"]=="cs2-prevention/1","防错规则版本不匹配。")
    recipes=catalog["recipes"]
    aliases={"@camera":{k for k,r in recipes.items() if "camera" in r},
             "@fight":{k for k,r in recipes.items() if r["slot"]=="fight"}}
    out={}
    for code,(group,rank,refs,title,action) in doc["rules"].items():
        need(re.fullmatch("[A-Z]+-[0-9]{3}",code) and group in GROUPS and
             rank in ("P0","P1","P2","P3") and title and action and refs,"规则字段缺失。")
        ids=set().union(*(aliases.get(k,{k}) for k in refs))
        need(ids<=recipes.keys(),code+" 关联的拍法不存在。")
        out[code]=dict(group=group,priority=rank,recipes=sorted(ids),title=title,action=action)
    need({r["group"] for r in out.values()}==GROUPS,"问题分类缺失。")
    return out


def checked(doc,book,index):
    """Case level belongs to ONE incident. A general rule needs independent corroboration."""
    need(doc["schema"]==SCHEMA and isinstance(doc["cases"],list),"反面问题库格式异常。")
    need(doc["digest"]==sb.digest({k:v for k,v in doc.items() if k!="digest"}),"问题库摘要不符。")
    seen,rows={},{}
    for x in doc["cases"]:
        code=x["rule"]
        need(code in book and re.fullmatch(r"[A-Za-z0-9_-]{1,64}",x["id"]) and
             x["id"] not in rows and x["level"] in ("E1","E2","E3") and
             set(x["recipes"])<=set(book[code]["recipes"]) and x["recipes"],"问题编号、证据或手法异常。")
        for key in ("incident","work","map","symptom","condition","cause","fix","result","source"):
            need(isinstance(x[key],str) and 0<len(x[key].strip())<=500,"问题记录缺失 "+key)
        slot=(x["work"],x["incident"],code)
        need(slot not in seen,"同次问题的重试或补拍不能重复计数。")
        seen[slot]=x["id"]
        if x["level"]=="E3":
            need(x.get("verified_by") in ("user","comparison") and
                 x.get("reference"),"E3 必须有已核对的修正对照。")
        ref=x.get("reference")
        if ref:
            film=index["films"].get(x["work"])
            need(film and ref["master"]==film["master"],"修正版与收藏版不匹配。")
            a,b=ref["range"]
            need(type(a) is int and type(b) is int and 1<=a<=b<=len(film["edits"]) and
                 ref["frames"]==[film["edits"][a-1]["frames"][0],film["edits"][b-1]["frames"][1]],
                 "修正版镜头范围不符。")
        rows[x["id"]]=x
    # Only an explicit, reviewed promotion can produce E4. Repeated takes never vote.
    for code,ids in doc.get("confirmed_rules",{}).items():
        need(code in book and isinstance(ids,list) and all(i in rows and rows[i]["rule"]==code
             and rows[i]["level"]=="E3" for i in ids) and len({rows[i]["work"] for i in ids})>=2,
             "E4 至少需要两部独立作品的修正证据。")
    return doc


def load(store,index,book):
    path=archive.plain(folder(store)/FILE)
    if not path.exists():
        return dict(cases=[],confirmed_rules={},digest=None)
    archive.stamp(path)
    return checked(sb.read(path),book,index)


def summary(book,history):
    counts=Counter(x["level"] for x in history["cases"])
    return dict(groups=len(GROUPS),rules=len(book),cases=len(history["cases"]),
                evidence={k:counts[k] for k in ("E1","E2","E3")},
                confirmed_rules=len(history["confirmed_rules"]),media_budget_bytes=LIMIT)


def related(history,code,recipe,scene):
    # Locations are illustrative. Never infer an obstacle from the map name alone.
    hits=[x for x in history["cases"] if x["rule"]==code and recipe in x["recipes"]
          and x["level"] in ("E2","E3")]
    best=max(hits,key=lambda x:(x["map"]==scene,x["level"]),default=None)
    return best["id"] if best else None
