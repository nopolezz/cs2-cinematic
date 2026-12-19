"""01-C. Bind reviewed shot decisions to the existing edit, without launching capture."""
from __future__ import annotations
from bisect import bisect_right
import re

from cutlist import require, RATE
import finish


def valid(value, lo, hi):
    return type(value) in (float, int) and lo <= value <= hi


def validate_shot(s, data):
    sid = s["id"]
    require(isinstance(data, dict) and not set(data)-{
        "trim", "pace", "shutter", "motion", "gain_db", "fade_ms", "focus",
        "flight", "replay_audio", "tail_audio", "ambience"
    }, sid+" 未知的后期参数。")
    if "trim" in data:
        v = data["trim"]
        require(isinstance(v, list) and len(v)==2 and all(type(x) is int for x in v)
                and s["in_tick"] <= v[0] < v[1] <= s["out_tick"]+1,
                sid+" 入剪区间越界，结束 Tick 不包含在内。")
    if "pace" in data:
        keys = data["pace"]
        require(isinstance(keys,list) and 2<=len(keys)<=32
                and all(isinstance(k,list) and len(k)==2 and valid(k[0],0,1)
                        and valid(k[1],.6,2.2) for k in keys)
                and keys[0][0]==0 and keys[-1][0]==1
                and all(a[0]<b[0] for a,b in zip(keys,keys[1:])), sid+" 变速关键点无效。")
    require(type(data.get("shutter",270)) is int and 180<=data.get("shutter",270)<=360,
            sid+" 快门角应为 180 至 360 的整数。")
    require(valid(data.get("motion",1),0,1.5), sid+" 方向模糊强度越界。")
    require(valid(data.get("gain_db",0),-24,0) and type(data.get("fade_ms",0)) is int
            and 0<=data.get("fade_ms",0)<=2000, sid+" 原声增益或淡出时间越界。")
    if "replay_audio" in data:
        require(s["kind"]=="reverse" and data["replay_audio"]=="perspective" and data.get("gain_db",0)<0,
                sid+" 回放空间声只用于已衰减的反打镜头。")
    if "tail_audio" in data:
        require(s["kind"]=="pov" and data["tail_audio"]=="natural", sid+" 原速枪尾只适用于主视角。")
    if "flight" in data:
        import flight
        require(s["kind"]=="rotate" and "trim" in data and "pace" not in data,
                sid+" 穿梭使用独立时钟，需明确转点区间且不能叠加普通变速。")
        flight.clock(data["flight"],*data["trim"])
    if "ambience" in data:
        room=data["ambience"]
        require(("flight" in data or "tail_audio" in data) and isinstance(room,dict)
                and set(room)=={"shot","start_tick","ms","gain_db"} and isinstance(room["shot"],str)
                and valid(room["start_tick"],0,10**7) and type(room["ms"]) is int and 100<=room["ms"]<=5000
                and valid(room["gain_db"],-24,10),sid+" 底声需来自同回合已选主视角，指定起点、毫秒和增益。")
    if "focus" in data:
        require(isinstance(data["focus"],dict), sid+" 焦区参数应为对象。")
        finish.settings(s["kind"], data["focus"])


def validate_design(graphics, shots):
    design = graphics.get("design", {})
    require(isinstance(design,dict) and not set(design)-{"card_style","color","asset","title","card"},
            "包装只能指定样式、颜色、资源摘要和入场时间。")
    if "card_style" in design:
        require(design["card_style"] in ("classic","silver","custom"), "未知卡面样式。")
    for key, regex in (("color",r"#[0-9a-fA-F]{6}"),("asset",r"[0-9a-f]{64}")):
        if key in design:
            require(isinstance(design[key],str) and re.fullmatch(regex,design[key]),"颜色或素材摘要无效。")
    for name in ("title","card"):
        if name not in design:
            continue
        cue=design[name]
        require(graphics[name] and isinstance(cue,dict)
                and not set(cue)-{"shot","offset","frames","tick","anchor"}
                and cue.get("shot") in shots and shots[cue["shot"]]["level"]!="optional"
                and type(cue.get("frames")) is int and 12<=cue["frames"]<=1200
                and type(cue.get("offset",0)) is int and abs(cue.get("offset",0))<=1200,
                "入场锚点、镜号或帧数无效。")
        require(cue.get("anchor","start") in ("start","end") and
                ("tick" not in cue or (type(cue["tick"]) is int and "anchor" not in cue)),
                "入场锚点选起点、终点或具体 Tick。")


def decisions(plan, board):
    import storyboard
    storyboard.check(plan, board)
    by_id = {s["id"]:s for s in plan["shots"]}
    shots = []
    for item in board["shots"]:
        sid = item["id"]
        s = dict(by_id[sid], edit_choice=item)
        if item.get("post",{}).get("trim"):
            s["edit_in"],s["edit_out"]=item["post"]["trim"]
        shots.append(s)
    ordered={s["id"]:s for s in shots}
    for s in shots:
        item=s["edit_choice"]
        match=item.get("camera",{}).get("match_tick")
        if match is not None and item["level"]!="optional":
            nxt=ordered[item["direct_next"]]
            require(s.get("edit_out",match)==match and nxt.get("edit_in",match)==match,
                    s["id"]+" 入剪边界与越肩回切点冲突。")
            s["edit_out"]=nxt["edit_in"]=match
        if item["protection"]:
            lo,hi=item["protection"]["interval"]
            require(s.get("edit_in",lo)<=lo and s.get("edit_out",hi+1)>hi,
                    item["id"]+" 切点破坏连杀保护区。")
    return shots


def bind(clips, shots):
    selected = {s["id"]:s for s in shots if s["edit_choice"]["level"]!="optional"}
    actual = list(dict.fromkeys(c["shot"] for c in clips))
    require(actual==list(selected), "分镜未完整入剪，请检查素材或冲突的备用镜头 "+
            " ".join(k for k in selected if k not in actual))
    for sid,s in selected.items():
        group = [c for c in clips if c["shot"]==sid]
        item = s["edit_choice"]
        hits = item["protection"]
        require([k for c in group for k in c["hits"]]==(hits["ticks"] if hits else []),
                sid+" 击杀归属不符合分镜。")
        for key,edge in (("edit_in",group[0]["lo"]),("edit_out",group[-1]["hi"])):
            if key in s:
                require(abs(edge-s[key])<=RATE/min(c["fps"] for c in group)/2+.001,
                        sid+" 素材不足以落实指定切点。")
        post = item.get("post",{})
        if "flight" in post:
            require(len(group)==1,sid+" 穿梭镜头不能拆成多条原片。")
        elapsed = 0
        duration = sum(c["count"]/c["fps"] for c in group)
        for c in group:
            c["post"] = post
            c["shot_clock"] = [elapsed,duration]
            elapsed += c["count"]/c["fps"]


def overlays(board, clips, defaults, total):
    graphics=board["graphics"]
    design=graphics.get("design",{})
    result=[]
    for name in ("title","card"):
        text=graphics[name]
        if text is None:
            continue
        kind="card" if name=="card" else ("clutch" if text.startswith("1v") else "multikill")
        cue=design.get(name)
        if cue is None:
            entry=next((v for v in defaults if v["kind"]==kind),None)
            require(entry is not None, "缺少 "+text+" 的动画窗口，请在 design 指定入场镜头和时长。")
            result.append(dict(entry,text=text))
            continue
        group=[c for c in clips if c["shot"]==cue["shot"]]
        require(group,"入场镜头未入剪。")
        if "tick" in cue:
            tick=cue["tick"]
            matches=[c for c in group if c["lo"]<=tick<c["hi"]]
            require(len(matches)==1, "入场事件不在指定镜头内或重复。")
            c=matches[0]
            pos=(tick-c["lo"])*c["fps"]/RATE
            at=c["a"]+min(c["n"]-1,bisect_right(c["edges"],pos)-1)
        else:
            at=group[-1]["b"] if cue.get("anchor")=="end" else group[0]["a"]
        start=at+cue.get("offset",0)
        require(0<=start<=total-cue["frames"],"动画超出成片边界。")
        result.append(dict(kind=kind,text=text,start=start,n=cue["frames"]))
    return sorted(result,key=lambda r:r["start"])


def configure(board, args, result, custom):
    require(args.finish and not args.legacy_timing and result.get("rhythm",{}).get("audio")=="native-pcm",
            "分镜后期需使用默认精修和原速声音。")
    g=board["graphics"]
    design=g.get("design",{})
    require(not ((args.no_title and g["title"]) or (args.no_card and g["card"])),
            "命令与分镜的字效或卡面要求冲突。")
    for c in result["clips"]:
        sid=c["shot"]
        if "focus" in c["post"]:
            require(sid not in custom or custom[sid]==c["post"]["focus"],sid+" 有冲突的焦区参数。")
            custom[sid]=c["post"]["focus"]
    if "card_style" in design:
        style=design["card_style"]
        require((style=="custom")==bool(args.card_layer), "卡面类型和自定义资源不一致。")
        require(args.card_style!="silver" or style=="silver","银色卡面参数与分镜冲突。")
        args.card_style=style
    color=design.get("color","#CAD1DC" if args.card_style=="silver" else None)
    if color:
        require(args.card_color is None or color.upper()==args.card_color.upper(),"卡面颜色与分镜冲突。")
        args.card_color=color
    if design.get("asset"):
        require(args.logo or args.card_layer,"分镜已绑定队标或卡面，请提供对应的本地资源。")
    return custom
