"""Bind a comment to a particular reviewed cut. Keep small fingerprints, never source media."""
from __future__ import annotations

import re

from demo_index import need
import project
import project_files as files
import storyboard as sb


CLOCK=r"(?<!\d)(\d{1,3})[:：]([0-5]\d)(?:[.](\d{1,3}))?(?!\d)"


def film(state,ref,*,current=True):
    if not ref:
        return None
    movie=files.verify(ref,True)
    if movie.name!="highlight.mp4" or not (movie.parent/"qc.json").exists():
        return None   # external export without a renderer manifest
    def read(name):
        return sb.read(files.safe_file(movie.with_name(name+".json")))
    qc=read("qc")
    timeline=read("timeline")
    sync=read("sync")
    need(qc["seal"]==sb.digest({k:v for k,v in qc.items() if k!="seal"})
         and qc["project"]==state["id"] and qc["movie"]==ref["sha256"]
         and movie.parent.name==qc["cut"]+"-"+str(qc["size"][1])
         and qc["decode"]=="pass" and qc["timeline"]==sb.digest(timeline)
         and qc["sync"]==sb.digest(sync) and timeline.get("recipe",{})==read("recipe")
         and timeline["schema"]=="cs2-movie/1" and timeline["fps"]==120,
         "审片版本、质检或声音记录不一致。")
    if current:
        spans=timeline["sections"]
        need([s["id"] for s in spans]==list(state["clips"]),"审片的片段顺序不符。")
        for s in spans:
            entry=state["clips"][s["id"]]
            if entry["board"]:
                expected=entry["board"]["digest"]
            else:
                need(state["workflow"]["mode"]=="A","本版缺少分镜。")
                expected=sb.build(sb.read(files.verify(entry["plan"],True)),{"graphics":{"title":None,"card":None}},
                                  stage="review",note="自动速剪默认镜头")["digest"]
            need(s["board"]==expected and
                 s["demo"]==entry["demo"] and s["round"]==entry["round"],"审片的分镜或比赛有变。")
    return timeline


def locate(state,timeline,target,at=None,kill=None):
    need(not (at is not None and kill is not None),"请分开定位时间和击杀。")
    if target!="all":
        clip,_,sid=target.partition("/")
        project.scope(state,clip,sid or None)
    frame=None
    if at is not None:
        m=re.fullmatch(CLOCK,at)
        need(timeline and m,"需要已核对的审片和分秒位置。")
        frame=(60*int(m[1])+int(m[2]))*120+int((m[3] or "").ljust(3,"0"))*120//1000
    if kill is not None:
        need(timeline and type(kill) is int and kill>0,"请按审片中实际击杀顺序定位。")
        hits=sorted(v for k,v in timeline["kills"].items()
                    if target=="all" or k.partition("/")[0]==target.partition("/")[0])
        need(kill<=len(hits),"本段没有该次击杀。")
        frame=hits[kill-1]
    if frame is not None:
        ids=[c["shot"] for c in timeline["clips"] if c["a"]<=frame<c["b"]]
        need(len(ids)==1 and target in ("all",ids[0],ids[0].partition("/")[0]),
             "时间或击杀与指定片段不一致，请核实审片版本。")
        target=ids[0]
        project.scope(state,*target.split("/"))
    return target,frame


def snapshot(state,ref,timeline,target):
    result=dict(movie=ref["sha256"] if ref else None,checked=False)
    if not timeline or "/" not in target:
        return result
    name,sid=target.split("/")
    group=[c for c in timeline["clips"] if c["shot"]==target]
    if not group:
        return result
    span=next(s for s in timeline["sections"] if s["id"]==name)
    checks=timeline["checks"][name]
    ok=all(checks[k]=="pass" for k in ("conformance","source","shots")) and not checks.get("minor")
    # A shot can be split into several timing segments. Exclude global ripple offsets.
    timing=[[c["n"],c["lo"],c["hi"],sb.digest(c["edges"])] for c in group]
    cuts=[[c["left"],c["right"],c["method"]] for c in timeline["cuts"] if target in (c["left"],c["right"])]
    post=[c["post"] for c in group]
    audio_keys=("gain_db","tail_audio","ambience","mute","audio")
    mix=timeline["mix"]
    features=dict(
        source=sb.digest([c["fingerprints"]["video"] for c in group]),
        audio=sb.digest([[c["fingerprints"]["audio"],{k:c["post"].get(k) for k in audio_keys}]
                         for c in group]),
        focus=sb.digest([c["focus"] for c in group]),
        mix=sb.digest(mix),timing=sb.digest(timing),joins=sb.digest(cuts),
        post=sb.digest([{k:v for k,v in p.items() if k not in audio_keys} for p in post]))
    board=state["clips"][name]["board"]
    if board and board["digest"]==span["board"]:
        b=sb.read(files.verify(board,True))
        shot=next(s for s in b["shots"] if s["id"]==sid)
        features["camera"]=sb.digest(shot.get("camera"))
    return dict(result,board=span["board"],scene=sb.digest([span["demo"],span["round"],target]),
                checked=ok,frames=[group[0]["a"],group[-1]["b"]],features=features,
                samples=sum(c["n"] for c in group),joins=cuts,shutter=post[0].get("shutter",270),
                push=group[0]["focus"].get("push"),gain_db=post[0].get("gain_db"),
                music_db=mix.get("music_db"),game_db=mix.get("game_db"))


def outcome(row,after,verified=None):
    before=row["before"]
    same=bool(after.get("scene") and before.get("scene")==after.get("scene"))
    diff=sorted(k for k in before.get("features",{}) if same and k in after["features"]
                and before["features"][k]!=after["features"][k])
    paired=bool(diff and after["movie"]!=before["movie"])
    relevant=set(diff)-{"mix"}
    if row["rule"]:
        if row["rule"].startswith("SOUND-"):
            relevant.intersection_update({"audio","timing","source"})
        else:
            relevant.discard("audio")
    local=paired and bool(relevant)
    direct=same and before["movie"]==after["movie"] and row["kind"]=="praise"
    level=1
    if local or direct:
        level=3 if after["checked"] else 2
    if verified:
        need(after["checked"] and (local or direct),"需要已核对的具体镜头和可验证的改动或明确好评。")
        level=4
    evidence=None
    if row["rule"] and row["kind"]=="fault":
        evidence="E3" if verified and local else "E2"
    return dict(level=level,evidence=evidence,diff=diff,after=after,verified=verified)
