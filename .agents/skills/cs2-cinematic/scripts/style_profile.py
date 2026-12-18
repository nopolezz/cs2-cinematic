"""A style is data. Never interpolate free-form observations into commands."""
from pathlib import Path
import json
import math
import re

TOPICS=("direction","camera","rhythm","look","card","title","transition")
BASE=Path(__file__).resolve().parents[1]/"references"/"cinematic-pro.json"

def read(path):
    if path.stat().st_size>2000000:raise ValueError("风格文件过大")
    return json.loads(path.read_text(encoding="utf-8-sig"))

def number(x,lo,hi):
    return type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi

def card(data):
    if not isinstance(data,dict) or set(data)!={"accent","phases"} or not re.fullmatch(r"#[0-9a-fA-F]{6}",data["accent"]):
        raise ValueError("卡面只接受主题色和阶段比例")
    q=data["phases"]
    if not isinstance(q,list) or len(q)!=4 or not all(number(x,.01,.99) for x in q) or not all(
            b-a>=.01 for a,b in zip(q,q[1:])) or q[2]>.72 or q[3]<.73:
        raise ValueError("卡面四个阶段必须有序并留出阅读时间")
    return data

def beats(q):
    if not isinstance(q,list) or len(q)!=3 or not all(number(x,.02,.99) for x in q) or not (
            .1<=q[0]<q[1]-.04 and q[1]<q[2]-.08):
        raise ValueError("请核对 VS、数字分离和离场三个时点")
    return q

def apply(args,report):
    profile=read(args.style)
    if profile.get("schema")!="cs2-style/1":raise ValueError("风格数据版本错误")
    report["style_name"]=profile["name"]
    if profile.get("beats") and not args.no_title:
        args.beats=beats(profile["beats"])
        report["clutch_beats"]=args.beats
    data=profile.get("card")
    if data is None or args.no_card or args.card_layer:return
    data=card(data)
    if args.card_style!="silver" and args.card_color is None:args.card_color=data["accent"]
    args.phases=data["phases"]
    report["card_phases"]=args.phases

def validate_rules(rules):
    for item in rules:
        if item["topic"] not in TOPICS or not all(isinstance(item[k],str) and item[k].strip()
            for k in ("when","do","avoid")):
            raise ValueError("需写明适用条件、实现和例外")
    return rules

def merge(name,parts):
    """Ordered components, e.g. use one reference's direction and another's card."""
    profile=dict(schema="cs2-style/1",name=name,rules=[],components={})
    for source,topics in parts:
        if source["schema"]!="cs2-style/1" or not topics or set(topics)-set(TOPICS):
            raise ValueError("风格或融合类别不正确")
        rules=validate_rules(source["rules"])
        for topic in topics:
            relevant=[r for r in rules if r["topic"]==topic]
            if not relevant and not (topic=="card" and source.get("card") or topic=="title" and source.get("beats")):
                raise ValueError("所选来源没有该类别 "+topic)
            profile["rules"]=[r for r in profile["rules"] if r["topic"]!=topic]+relevant
            profile["components"][topic]=source["name"]
            if topic=="title":
                profile.pop("beats",None)
                if source.get("beats"):profile["beats"]=beats(source["beats"])
            if topic=="card":
                profile.pop("card",None)
                if source.get("card"):profile["card"]=card(source["card"])
    return profile
