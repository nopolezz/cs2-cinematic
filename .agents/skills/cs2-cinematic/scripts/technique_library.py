"""Portable techniques and a small, external index of actual edits. No media copies."""
from __future__ import annotations

from collections import defaultdict
import json
import math
from pathlib import Path
import re
import statistics

import archive
import camera_motion
import learn
import setup_env as setup
import storyboard
import style_notes
from demo_index import need


CATALOG = Path(__file__).resolve().parents[1]/"references"/"techniques.json"
INDEX = "cs2-technique-index/1"
FOLDER = "统一风格库"
MAP = "经验对照.json"
FILE = "经验索引.json"
SLOTS = {"fight","lead","insert","gap","opening","finish","replay"}


def catalog():
    d = storyboard.read(CATALOG)
    parts,recipes = d["parts"],d["recipes"]
    need(d["schema"]=="cs2-techniques/1" and not parts.keys() & recipes.keys()
         and set(d["groups"])=={p["group"] for p in parts.values()},"手法库分类有误。")
    for key,p in parts.items():
        need(type(p["level"]) is int and p["level"] in (1,2,3,4) and p["name"] and p["do"] and p["avoid"]
             and (p["level"]<4 or p.get("approval"))
             and ("move" not in p or p["move"] in camera_motion.MOVES),key+" 手法不完整。")
    for key,r in recipes.items():
        need(r["slot"] in SLOTS and r["when"] and r["steps"] and set(r["steps"])<=parts.keys()
             and type(r.get("cap",4)) is int and 1<=r.get("cap",4)<=4
             and len(r["modes"])==3 and all(type(x) is int and 0<=x<=100 for x in r["modes"])
             and r["beat"] in ("neutral","strong","drive","rise"),key+" 组合条件无效。")
        if "camera" in r:
            need(r["camera"] in r["steps"] and "move" in parts[r["camera"]],key+" 缺少相机预设。")
        r["level"] = min(r.get("cap",4),min(parts[x]["level"] for x in r["steps"]))
        if r["level"]==4 and not r.get("approval"):
            r["level"]=3
        if r["slot"]=="fight" and r["level"]>=3 and not r.get("manual"):
            need(isinstance(r.get("post"),dict),key+" 缺少可执行的后期参数。")
    return d


def folder(store=None):
    if store:
        archive.plain(Path(store))
    return setup.checked(archive.plain(learn.store_path(store))/FOLDER)


def span(values):
    if not values:
        return None
    need(all(type(x) in (int,float) and math.isfinite(x) for x in values),"归档数值非有限。")
    return [round(float(x),3) for x in (min(values),statistics.median(values),max(values))]


def rows(note, hand):
    """One occurrence per final edit. A reused source curve is never guessed to fit a crop."""
    if style_notes.compact(note):
        return style_notes.rows(note, span)
    edits = note["edit"]
    need(note["schema"] in ("style-notes/1","style-notes/2") and note["fps"]==120
         and edits and note["camera_keys"][-2:]==["fov","roll"],"未支持的归档格式。")
    table = [[v.strip() for v in line.strip("|").split("|")] for line in hand.splitlines()
             if re.match(r"^\|\s*\d+:\d\d\.\d+\s*\|",line)]
    need(len(table)>=len(edits),"缺少成片镜头表。")
    result, cursor = [],0
    for i,((a,b,key),row) in enumerate(zip(edits,table[-len(edits):]),1):
        need(a==cursor and type(b) is int and b>a and row[1]==key, "镜头表顺序或区间不匹配。")
        minute,second = row[0].split(":")
        need(abs((int(minute)*60+float(second))*120-a)<1,"镜头表与成片时钟不符。")
        cursor = b
        curve = note.get("curves",{}).get(key,{})
        cam_id = curve.get("camera",key)
        cam = note.get("camera",{}).get(cam_id,{})
        keys = cam.get("keys",[])
        edges = curve.get("source_frame_edges",[])
        item = dict(index=i,shot=key,frames=[a,b],title=row[-1][:160],
                    kind=curve.get("kind",cam.get("view","unknown")),tags=[])
        if cam:
            item.update(camera=cam_id, key_count=len(keys))
        if keys:
            item.update(fov=span([k[7] for k in keys]),roll=span([k[8] for k in keys]))
        fps = curve.get("fps",cam.get("source_fps"))
        if edges and len(edges)==b-a+1 and fps in (240,480):
            need(all(y>x for x,y in zip(edges,edges[1:])), "归档曝光曲线倒退。")
            item["speed"] = span([(y-x)*120/fps for x,y in zip(edges,edges[1:])])
        else:
            item["curve"] = "trimmed" if edges else "unavailable"
        if curve.get("shutter") is not None:
            angle = curve["shutter"]
            item["shutter"] = span(angle if isinstance(angle,list) else [angle])
        result.append(item)
    need(cursor==note["master"].get("frames",cursor),"镜头表总长不匹配。")
    return result


def annotate(table, tags, d):
    """Curated ranges are 1-based, inclusive. Count a contiguous example only once."""
    known = d["parts"].keys() | d["recipes"].keys()
    examples = []
    for first,last,ids,detail in tags:
        need(type(first) is int and type(last) is int and 1<=first<=last<=len(table)
             and isinstance(detail,str) and 0<len(detail)<=180 and ids and set(ids)<=known,
             "经验对照的镜头范围或手法编号无效。")
        for row in table[first-1:last]:
            row["tags"] = sorted(set(row["tags"])|set(ids))
        examples.append(dict(range=[first,last],tags=ids,note=detail))
    return examples


def build(store, masters):
    dest = folder(store)
    notes = setup.checked(dest.parent/"成片经验")
    mapping = setup.checked(dest/MAP)
    guide = storyboard.read(mapping) if mapping.is_file() else {}
    d = catalog()
    movies = {}
    for p in masters:
        p = archive.plain(p)
        need(p.suffix.lower()==".mp4" and p.name not in movies,"需要没有重名的 MP4 收藏版。")
        movies[p.name]=p
    films, cases, seen = {},defaultdict(list),set()
    for parent in sorted(notes.iterdir()):
        if not setup.checked(parent).is_dir():
            continue
        file = setup.checked(parent/"镜头参数.json")
        if not file.exists():
            continue
        note = storyboard.read(file)
        info = note["master"]
        name = parent.name
        vid = movies.get(info["file"])
        need(vid is not None, name+" 缺少对应收藏版。")
        before = archive.stamp(vid)
        need(before[2]==info["bytes"] and info["sha256"] not in seen
             and archive.digest(vid)==info["sha256"] and before==archive.stamp(vid),
             name+" 收藏版不符或重复。")
        seen.add(info["sha256"])
        hashes = archive.check_notes(parent,info if style_notes.compact(note) else dict(info,frames=note["edit"][-1][1]))
        hand = (parent/"拍摄与剪辑手册.md").read_text("utf-8-sig")
        tech = (parent/"技术手法.md").read_text("utf-8-sig")
        need(storyboard.read(file)==note and hashes==archive.check_notes(parent,info if style_notes.compact(note) else dict(info,frames=note["edit"][-1][1])),
             "读取期间笔记有变。")
        table = rows(note,hand)
        tags = guide.get(info["sha256"])
        if tags is None:
            tags = style_notes.suggestions(note) if style_notes.compact(note) else []
        examples = annotate(table,tags,d)
        for i,item in enumerate(examples):
            for key in set(item["tags"]):
                cases[key].append([name,i])
        films[name] = dict(master=info["sha256"], hashes=hashes, edits=table, cases=examples,
                           headings=[x[3:120] for x in tech.splitlines() if x.startswith("## ")])
    need(films and not set(guide)-seen and len(films)==len(movies),
         "收藏版、成片经验或经验对照未能一一匹配。")
    record = dict(schema=INDEX,films=films, cases=dict(cases),mapping=storyboard.digest(guide))
    record["digest"] = storyboard.digest(record)
    dest.mkdir(exist_ok=True,parents=True)
    out = setup.checked(dest/FILE)
    if out.exists():
        old = storyboard.read(out)
        need(out.stat().st_nlink==1 and old.get("schema")==INDEX and
             old.get("digest")==storyboard.digest({k:v for k,v in old.items() if k!="digest"}),
             "当前索引不是可重建的独立文件，已保留。")
    setup.commit(out,json.dumps(record,ensure_ascii=False,allow_nan=False,separators=(",",":")))
    return record


def load(store=None):
    dest=folder(store)
    path=setup.checked(dest/FILE)
    if not path.is_file():
        return {"cases":{},"films":{}}
    data=storyboard.read(path)
    mapping=setup.checked(dest/MAP)
    need(data["schema"]==INDEX and data["digest"]==storyboard.digest({k:v for k,v in data.items() if k!="digest"})
         and data["mapping"]==storyboard.digest(storyboard.read(mapping) if mapping.is_file() else {}),
         "手法索引或经验对照有变，请先重新索引。")
    # Only reread small notes on lookup, never rehash or copy video here.
    for name,film in data["films"].items():
        need(Path(name).name==name and name not in (".",".."),"成片目录异常。")
        parent=archive.plain(dest.parent/"成片经验"/name)
        files=film["hashes"]
        need(set(files)=={"拍摄与剪辑手册.md","技术手法.md","镜头参数.json"} and
             all(archive.digest(archive.plain(parent/key))==v for key,v in files.items()),
             name+" 经验文件有变，请重新索引。")
    return data


def examples(index,key,limit=2,*,parameters=False):
    hits=index["cases"].get(key,[])
    out=[]
    for name,i in hits[:limit]:
        film=index["films"][name]
        item=film["cases"][i]
        a,b=item["range"]
        first,last=film["edits"][a-1],film["edits"][b-1]
        sample=dict(film=name,frames=[first["frames"][0],last["frames"][1]],
                    range=[a,b],note=item["note"])
        if parameters:
            sample["edits"]=[{k:v for k,v in e.items() if k!="tags"} for e in film["edits"][a-1:b]]
        out.append(sample)
    return out


def summary(d,index):
    return dict(groups=len(d["groups"]),parts=len(d["parts"]),recipes=len(d["recipes"]),
                films={k:dict(edits=len(f["edits"]),cases=len(f["cases"]),
                              exact_curves=sum("speed" in c for c in f["edits"]),
                              tagged=sum(bool(c["tags"]) for c in f["edits"]))
                       for k,f in index["films"].items()})
