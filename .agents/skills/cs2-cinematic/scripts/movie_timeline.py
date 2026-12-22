"""One integer frame clock for the entire cut. No file access or game calls."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from copy import deepcopy
from itertools import groupby
import math
import numpy as np

from cutlist import require

FPS, SR, STEP = 120, 48000, 400


def number(v, low, high):
    require(type(v) in (int, float) and math.isfinite(v) and low <= v <= high, "数值超出范围。")
    return v


def protected(c):
    """Keep action, sound islands, authored FPV paths and exact event exposures intact."""
    edges, n = c["edges"], c["n"]
    limits = c.get("limits",{})
    if (c["post"].keys() & {"flight", "pace", "ambience", "trim"} or limits.get("locks")
            or "cut" not in limits.get("allow",["cut"])):
        return 0, n
    windows = [(v-16, v+25) for v in c["moments"].values()]
    if limits.get("protection"):
        a,b = limits["protection"]["interval"]
        windows.append((bisect_right(edges,(a-c["lo"])*c["fps"]/64)-1,
                        bisect_left(edges,(b+1-c["lo"])*c["fps"]/64)))
    for lo, hi in c["rhythm"]["guards"]:
        windows.append((bisect_right(edges, lo*c["fps"]/SR)-3,
                        bisect_left(edges, hi*c["fps"]/SR)+2))
    for label, lo, hi in c["rhythm"].get("actions", []):
        if label not in ("run", "move", "hold"):
            windows.append((bisect_right(edges, (lo-c["lo"])*c["fps"]/64)-2,
                            bisect_left(edges, (hi-c["lo"])*c["fps"]/64)+1))
    return (max(0, min((a for a, _ in windows), default=n)),
            min(n, max((b for _, b in windows), default=0)))


def resize(c, start, stop, delta):
    """Warp only an unprotected interval, with 1:1 endpoint derivatives."""
    width = stop-start
    require(width >= max(8, 2*abs(delta)) and width+delta >= 6,
            c["shot"]+" 没有足够的非交战余量，保留原击杀和节拍，请调整修改量或换切点。")
    old = np.asarray(c["edges"], dtype=float)
    u = np.linspace(0, 1, width+delta+1)
    x = start+u*(width+delta)-delta*u*u*(3-2*u)
    clock = np.r_[np.arange(start), x, np.arange(stop+1, len(old))]
    edges = np.interp(clock, np.arange(len(old)), old)
    pace = np.diff(edges)*FPS/c["fps"]
    local = pace[start:stop+delta]
    require(local.min() >= .5 and local.max() <= 3.2 and np.diff(edges).min()>=.99999
            and np.diff(edges).max()<14, "返工所需速度超出安全范围。")
    r = c["rhythm"]
    vectors = np.zeros((len(old)-1, 2))
    for i, dx, dy in r["vectors"]:
        vectors[i] = [dx, dy]
    revised = []
    for i, pos in enumerate((clock[1:]+clock[:-1])*.5):
        v = vectors[int(pos)]*(clock[i+1]-clock[i])
        length = math.hypot(*v)
        if length >= .8:
            v *= min(1., (14 if c["kind"]=="pov" else 9)/length)
            revised.append([i, *np.round(v, 1).tolist()])
    r.update(vectors=revised, low=float(pace.min()), high=float(pace.max()),
             fast_frames=int((pace>1.05).sum()), slow_frames=int((pace<.95).sum()))
    c.update(n=c["n"]+delta, edges=edges.tolist())
    c["moments"] = {t:v+delta if v >= stop else v for t,v in c["moments"].items()}


def reframe(clips):
    cursor = 0
    for _, seq in groupby(clips, key=lambda c:(c["section"], c["sequence"]["id"])):
        group = list(seq)
        start, width = cursor, sum(c["n"] for c in group)
        for c in group:
            c.update(a=cursor, b=cursor+c["n"])
            c["sequence"].update(offset=cursor-start, frames=width)
            cursor = c["b"]
    return cursor


def anchors(clips):
    return {(c["shot"], t):c["a"]+v for c in clips for t,v in c["moments"].items()}


def move_hits(clips, overlays, targets, kills):
    """Shift each protected group as a whole. Borrow from both handles, keep length."""
    require(isinstance(targets,list),"多点对齐需给出数组。")
    seen, by_clip = set(), {}
    owners = {f"{c['section']}/{t}":c for c in clips for t in c["hits"]}
    for item in targets:
        require(isinstance(item,dict) and set(item)=={"event","ms"} and item["event"] in owners
                and item["event"] not in seen, "锚点重复或不属于本片。")
        k=item["event"]
        seen.add(k)
        c=owners[k]
        delta=round(number(item["ms"],0,86400000)*FPS/1000)-kills[k]
        require(abs(delta)<=12 and by_clip.setdefault(c["shot"],delta)==delta,
                "同一组交火的相对节奏须保留，单次对齐最多移动 12 帧。")
    for c in clips:
        delta=by_clip.get(c["shot"])
        if not delta:
            continue
        a,b=protected(c)
        require(a>0 and b<c["n"] and not any(o["start"]<c["b"] and o["start"]+o["n"]>c["a"] for o in overlays),
                "不能移动锁定镜头、飞行、包装或无余量的交火。")
        resize(c,0,a,delta)
        resize(c,b+delta,c["n"],-delta)
        for t in c["hits"]:
            kills[f"{c['section']}/{t}"]=c["a"]+c["moments"][str(t)]


def music_parts(recipe,total):
    parts=recipe.get("phrases",[])
    require(isinstance(parts,list) and len(parts)<=32,"乐句列表无效。")
    result=[]
    end=0
    for p in parts:
        require(isinstance(p,dict) and set(p)=={"at_ms","source_ms","fade_ms"},"请明确两段乐句和交叉淡化长度。")
        t=round(number(p["at_ms"],0,86400000)*48)
        pos=round(number(p["source_ms"],0,86400000)*48)
        overlap=round(number(p["fade_ms"],10,2000)*48)
        require(t>end and t+overlap<total*STEP,"乐句交叉淡化越界或重叠。")
        result.append(dict(at=t,source=pos,overlap=overlap))
        end=t+overlap
    return result


def transition(a,b,value,overlays):
    spec=dict(method=value) if isinstance(value,str) else value
    require(isinstance(spec,dict) and spec.get("method") in ("cut","whip","ground","cover","match","fpv"),
            "未知的转场。")
    kind=spec["method"]
    aligned=kind in ("match","fpv")
    require(set(spec)==({"method","dx","dy","scale","frames"} if aligned else {"method"}),
            "动作匹配与归位需要实测对位参数。")
    if kind=="cut":
        return spec
    n=spec.get("frames",6 if kind=="whip" else 10)
    require(type(n) is int and 4<=n<=24,"衔接时长不合理。")
    if aligned:
        scale=number(spec["scale"],1,1.045)
        for name,half in (("dx",960),("dy",540)):
            number(spec[name],-half*(scale-1),half*(scale-1))
        require(kind!="fpv" or b["kind"]=="pov","归位须回到第一人称。")
    for c,left in ((a,True),(b,False)):
        # Match adjusts only the incoming plate. Never rewrite flight or locked geometry.
        if left and aligned:
            continue
        plate=c
        if aligned:
            # A trim fixes source boundaries. These transforms leave every sample in place.
            plate=dict(c,post={k:v for k,v in c["post"].items() if k!="trim"})
        lo,hi=protected(plate)
        require((c["n"]-hi if left else lo)>=n,"转场会覆盖关键动作、原声或锁定镜头。")
    require(not any(o["start"]<b["a"]+n and o["start"]+o["n"]>b["a"]-(0 if aligned else n)
                    for o in overlays),"转场不能遮住嵌字或卡面。")
    return spec


def story_review(clips,cuts,total):
    """Return review points, not editorial vetoes or a demand to re-record."""
    notes=[]
    for i,c in enumerate(clips):
        def flag(code,**values):
            notes.append(dict(shot=c["shot"],reason=code,**values))
        hits=[c["moments"][str(t)] for t in c["hits"]]
        if hits and c["n"]-max(hits)<24:
            flag("short_release",frames=c["n"]-max(hits))
        speed=np.diff(c["edges"])*FPS/c["fps"]
        runs=np.diff(np.r_[0,(speed>1.65).astype(int),0])
        for lo,hi in zip(np.where(runs==1)[0],np.where(runs==-1)[0]):
            if hi-lo>=FPS and c["kind"]=="pov":
                flag("long_fast_pov",start=c["a"]+int(lo),frames=int(hi-lo))
        if i and cuts[i-1]["method"]=="cut":
            prev=clips[i-1]
            if cuts[i-1]["cross"]:
                flag("confirm_action_match",frame=c["a"])
            elif c["lo"]-prev["hi"]>64:
                flag("explain_gap",frame=c["a"],ticks=c["lo"]-prev["hi"])
        if hits and c["a"]+max(hits)>total-48:
            flag("check_ending",frames=total-c["a"]-max(hits))
    return notes


def compose(sections, recipe, music=None):
    """Consume validated single-round reports, never rendered round movies."""
    require(sections and isinstance(recipe, dict) and not set(recipe)-{
        "shots", "joins", "music_ms", "music_db", "sync", "game_db", "phrases", "anchors", "fade_ms", "end_frames"}, "全片参数不完整或含未知项目。")
    clips, overlays, spans, kills = [], [], [], {}
    total = 0
    for key, r in sections.items():
        require(r["clips"] and r["fps"] == FPS and r["finish"] == "opencl-1"
                and r["rhythm"]["audio"] == "native-pcm", key+" 缺少高帧精修或自然原声。")
        cursor, owners = 0, {}
        for c in deepcopy(r["clips"]):
            require(c["a"] == cursor and c["b"] == cursor+c["n"] and c["n"] > 0
                    and c["fps"] in (240, 480) and len(c["edges"]) == c["n"]+1
                    and c["edges"][0] == 0 and abs(c["edges"][-1]-c["count"]) < .001
                    and np.all(np.diff(c["edges"]) > 0), key+" 原片时钟不连续。")
            cursor = c["b"]
            for tick in c["hits"]:
                v = c["moments"][str(tick)]
                require(0 <= v < c["n"] and str(tick) not in owners, "命中越界或重复。")
                owners[str(tick)] = c["a"]+v
                kills[f"{key}/{tick}"] = total+c["a"]+v
            c.update(shot=key+"/"+c["shot"], section=key)
            if c["post"].get("ambience"):
                c["post"]["ambience"]["shot"] = key+"/"+c["post"]["ambience"]["shot"]
            clips.append(c)
        require(cursor == r["frames"] and owners == {str(t):v for t,v in r["kills"].items()},
                key+" 击杀归属或帧数不符。")
        for layer in r["overlays"]:
            require(0 <= layer["start"] <= cursor-layer["n"], "叠层越界。")
            overlays.append(dict(layer, start=total+layer["start"], section=key, style=r["style"]))
        spans.append(dict(id=key, start=total, end=total+cursor, demo=r["sha256"],
                          round=r["round"], board=r["storyboard"]["digest"]))
        total += cursor
    reframe(clips)
    fixed = anchors(clips)
    names = [c["shot"] for c in clips]
    changes, joins = recipe.get("shots", {}), recipe.get("joins", {})
    require(len(names)==len(set(names)) and isinstance(changes,dict) and isinstance(joins,dict)
            and not set(changes)-set(names) and not set(joins)-set(names[:-1]), "镜头或衔接编号有误。")
    touched = set()
    for i,c in enumerate(clips):
        p = changes.get(c["shot"], {})
        require(isinstance(p,dict) and not set(p)-{"push","gain_db","extend","fires"}, "未知的局部修改。")
        require(not p or not c.get("limits",{}).get("locks"), "镜头已锁定，请先修订分镜。")
        if "push" in p:
            require("grade" in c.get("limits",{}).get("allow",["grade"])
                    and "push" not in c["post"].get("focus",{}), "推镜受分镜约束。")
            c["focus"]["push"] = number(p["push"], 0, .085)
        if "gain_db" in p:
            c["post"]["gain_db"] = number(p["gain_db"], -30, 6)
        if "fires" in p:
            marks=p["fires"]
            require(isinstance(marks,list) and marks, "需要实测的开火标记。")
            seen=set()
            for mark in marks:
                require(isinstance(mark,dict) and set(mark)=={"tick","frame","sample"}
                        and all(type(v) is int for v in mark.values())
                        and mark["tick"] not in seen and any(k=="fire" and t==mark["tick"]
                            for k,t in c["rhythm"]["events"]), "实测枪声须绑定本镜唯一的开火事件。")
                seen.add(mark["tick"])
            c["post"]["fires"]=deepcopy(marks)
        if "extend" in p:
            delta = p["extend"]
            require(i+1 < len(clips) and type(delta) is int and 0 < delta <= FPS
                    and not touched.intersection((i,i+1)), "延长需要独立的相邻镜头。")
            right = clips[i+1]
            require(not any(o["start"] < right["b"] and o["start"]+o["n"] > c["a"]
                            for o in overlays), "时间调整涉及包装，请一起复核。")
            resize(c, protected(c)[1], c["n"], delta)
            resize(right, 0, protected(right)[0], -delta)
            touched.update((i,i+1))
    require(reframe(clips)==total and anchors(clips)==fixed, "返工会移动关键动作或改变全片长度。")
    original=kills.copy()
    move_hits(clips,overlays,recipe.get("anchors",[]),kills)
    require(reframe(clips)==total, "多点节拍破坏了全片长度。")
    for c in clips:
        for tick,v in c["moments"].items():
            require(bisect_right(c["edges"],(int(tick)-c["lo"])*c["fps"]/64)-1==v,
                    "返工后命中落帧与原片不符。")
    for span in spans:
        group = [c for c in clips if c["section"] == span["id"]]
        span.update(start=group[0]["a"], end=group[-1]["b"])
    cuts = []
    for a,b in zip(clips, clips[1:]):
        spec=transition(a,b,joins.get(a["shot"], "cut"),overlays)
        cuts.append(dict(left=a["shot"], right=b["shot"], frame=b["a"], **spec,
                         cross=a["section"]!=b["section"]))
    for left,right in zip(cuts,cuts[1:]):
        def width(join):
            return join.get("frames",{"cut":0,"whip":6}.get(join["method"],10))
        require(left["frame"]+width(left)<=right["frame"]-(0 if "scale" in right else width(right)),
                "相邻转场区间重叠，请缩短或取消其中一次。")
    require(music or not {"sync","music_ms","music_db","phrases","anchors","fade_ms"}.intersection(recipe), "请先登记配乐。")
    parts=music_parts(recipe,total)
    release=recipe.get("end_frames",30)
    require(type(release) is int and 0<=release<=240,"结尾淡出需在 0 至 240 帧。")
    offset = round(number(recipe.get("music_ms",0),0,86400000)*48)
    if "sync" in recipe:
        sync = recipe["sync"]
        require(isinstance(sync,dict) and set(sync)=={"event","ms"} and sync["event"] in kills
                and "music_ms" not in recipe, "请给出唯一的音乐与击杀对齐点。")
        offset = round(number(sync["ms"],0,86400000)*48)-kills[sync["event"]]*STEP
        require(kills[sync["event"]]==original[sync["event"]] and not any(p["at"]<=kills[sync["event"]]*STEP for p in parts),
                "原曲主锚点不能再次移位或跨越乐句重排。")
        require(offset>=0, "配乐起点不足，请调整音乐锚点。")
    shutters = {c["post"].get("shutter",270) for c in clips}
    return dict(schema="cs2-movie/1", fps=FPS, frames=total, samples=total*STEP, kills=kills,
                end_frames=release, review=story_review(clips,cuts,total), clips=clips, sections=spans, cuts=cuts, overlays=overlays, storyboard=True,
                finish="opencl-1", quality_profile="cinematic-v3", rhythm=dict(audio="native-pcm"),
                shutter=next(iter(shutters)) if len(shutters)==1 else "per-shot",
                mix=dict(music=music, offset=offset, phrases=parts, fade_ms=number(recipe.get("fade_ms",240),20,5000), music_db=number(recipe.get("music_db",-7),-40,0),
                         game_db=number(recipe.get("game_db",-2),-30,6)))
