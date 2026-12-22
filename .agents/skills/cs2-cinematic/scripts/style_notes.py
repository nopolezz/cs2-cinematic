"""Read compact private camera notes. Keep them separate from the public recipe catalogue."""
import math
from demo_index import need


def finite(x):
    return type(x) in (float, int) and math.isfinite(x)


def compact(note):
    return (not note.get("schema") or note.get("schema") == "style-notes/3") and "cameras" in note


def rows(note, span):
    cameras = note["cameras"]
    need(note["fps"] == 120 and note["edit"] and isinstance(cameras, dict), "没有可检索的镜头。")
    result, cursor = [], 0
    for i, cut in enumerate(note["edit"], 1):
        a, b, key = cut["start"], cut["end"], cut["source"]
        need(type(a) is int and a == cursor and type(b) is int and a < b
             and key in cameras and isinstance(cut["purpose"], str) and cut["purpose"].strip(),
             "镜头区间、用途或来源缺失。")
        cam = cameras[key]
        fps = cam["fps"]
        need(fps in (240,480) and cam["mode"] in ("free","POV") and cam["end_exclusive"]>0,
             "请核对实录时钟和机位。")
        limit = cam["end_exclusive"]
        keys = cam["keyframes"] or []
        item = dict(index=i, shot=f"E{i:02}", camera=key, kind=cam["mode"], frames=[a,b],
                    key_count=len(keys), title=cut["purpose"][:160], tags=[])
        if cam["mode"] == "free":
            need(keys and all(len(v)==9 and all(map(finite,v)) and 0<v[7]<180 for v in keys)
                 and all(y[0]>x[0] for x,y in zip(keys,keys[1:])), "相机关键帧无效。")
            item.update(fov=span([k[7] for k in keys]),roll=span([k[8] for k in keys]))
        if "freeze_tick" in cut:
            need(0<=cut["freeze_tick"]<limit, "锁帧超出实录。")
            item["curve"]="fixed"
        else:
            nodes=cut["time_curve"]
            need(len(nodes)>=2 and nodes[0][0]==a and nodes[-1][0]==b
                 and all(type(x) is int and finite(t) and 0<=t<=limit for x,t in nodes)
                 and all(y>x and s>t for (x,t),(y,s) in zip(nodes,nodes[1:])), "关键帧变速区间不连续。")
            # These are segment averages, never expose them as measured per-frame extrema.
            item["segment_speed"]=span([(s-t)*120/(64*(y-x)) for (x,t),(y,s) in zip(nodes,nodes[1:])])
            item["curve"]="knots"
            item["shutter"]=span([cut.get("post",{}).get("shutter",note.get("shutter",270))])
        for event in cut.get("events",[]):
            need(a<=event["frame"]<b and 0<=event["tick"]<limit, "事件超出镜头。")
        result.append(item)
        cursor=b
    need(cursor==note["master"]["frames"],"终版帧数不符。")
    return result


def suggestions(note):
    """Evidence tags only. Manual mappings override these. Never promote a recipe."""
    cases=[]
    for i,c in enumerate(note["edit"],1):
        cam=note["cameras"][c["source"]]
        desc=c["purpose"]
        tags=[]
        if "freeze_tick" in c and c.get("quad"):
            tags.append("wall")
        elif cam["mode"]=="POV":
            tags.append("pov")
            if c.get("sounds"):tags.append("native")
            own=[k["frame"] for k in c.get("events",[]) if k["role"]=="主角击杀"]
            if any(0<y-x<=120 for x,y in zip(own,own[1:])):tags.append("burst")
            if any(i["role"]=="主角击杀" for i in c.get("events",[])) and "末杀" in desc:
                tags.append("tail")
        elif any(i["role"]=="回放" for i in c.get("events",[])):
            tags.extend(["reaction","echo"])
        elif "穿门" in desc or "追敌" in desc or "穿梭" in desc:
            tags.extend(["flight","travel"])
        elif "协同" in desc:
            tags.append("shared_frame")
        elif "跟闪" in desc:
            tags.append("flash_track")
        elif "旁观" in desc:
            tags.append("observer")
        elif "引入" in desc:
            tags.append("entry_path")
        if not tags:
            continue
        if c.get("pre_roll") and i>1 and "归位" in desc:
            cases.append([i-1,i,["match","pov"],"预留双机位重叠，先核对远景与枪模，再交还第一人称。"])
        cases.append([i,i,list(dict.fromkeys(tags)),desc[:160]])
    return cases
