"""Conform replacement shots to a previously reviewed edit without opening paths from it."""
from cutlist import require, speed_curve


def pin(plan,previous,replace):
    require(previous.get("schema")=="cs2-edit/1" and previous["sha256"]==plan["sha256"]
            and previous["round"]==plan["round"] and previous["fps"]==120,
            "对照时间线与本次 Demo、回合或输出规格不同。")
    angles=[c.get("post",{}).get("shutter",270) for c in previous["clips"]]
    require(angles and all(type(v) is int and 180<=v<=360 for v in angles)
            and previous["shutter"]==(angles[0] if len(set(angles))==1 else "per-shot"),
            "对照时间线快门角不一致。")
    pinned={}
    for c in previous["clips"]:
        sid=c["shot"]
        require(not c["legacy"] and sid not in pinned,"按帧对齐仅支持每镜一条的项目原片。")
        pinned[sid]=c["source"]
    require(len(set(replace))==len(replace) and set(replace)<=set(pinned),"指定了重复或未知的替换镜头。")
    return {s:v for s,v in pinned.items() if s not in replace}


def conform(edit,previous,replace):
    old=previous["clips"]
    require(len(old)==len(edit["clips"]),"新旧镜头数量不一致。")
    cursor=0
    for c,ref in zip(edit["clips"],old):
        sid=c["shot"]
        n=ref["n"]
        require(c.get("post",{}).get("shutter",270)==ref.get("post",{}).get("shutter",270),
                sid+" 快门角有变，请重新核对时间线。")
        require(type(n) is int and n>0 and ref["a"]==cursor and ref["b"]==cursor+n
                and all(c[k]==ref[k] for k in ("shot","kind","hits","fps")),
                sid+" 分镜顺序、动作或帧区间不一致。")
        if sid in replace:
            require(c["source"]!=ref["source"],sid+" 未找到新的替换素材。")
            require(not c["moments"] and not ref["moments"] and not c["hits"],
                    sid+" 含关键事件，应重新编排并核对时间线。")
            require(abs(c["lo"]-ref["lo"])<=1 and abs(c["hi"]-ref["hi"])<=1
                    and n<=c["count"] and abs(c["n"]-n)<=max(2,.02*n),
                    sid+" 超出可微调范围，不能保持原切点。")
            # A new camera's motion estimates and sound guards must agree with its own clock.
            if edit.get("rhythm"):
                require(c["n"]==n and c["sequence"]==ref["sequence"],
                        sid+" 替换后的节奏改变了切点，请去掉 --match 重新编排。")
                c.update(a=cursor,b=cursor+n)
                cursor+=n
                continue
            # Regenerate the reviewed curve locally, then map its fractions to the replacement.
            count=ref["count"]
            require(type(count) is int and 0<count<=62*c["fps"] and abs(count-c["count"])<=c["fps"]/32+2,
                    sid+" 原始采样范围不同。")
            clock=speed_curve(count,c["fps"],c["kind"],[],False)
            require(len(clock)==n+1 and clock==ref["edges"],sid+" 参考速度曲线不一致。")
            edges=[t*c["count"]/count for t in clock]
            require(all(.999999<=y-x<14 for x,y in zip(edges,edges[1:])),sid+" 源帧不足或速度异常。")
            c.update(edges=edges,n=n)
        else:
            require(all(c[k]==ref[k] for k in ("source","first","count","n","moments","edges")),
                    sid+" 原片或速度曲线已更改。")
        c.update(a=cursor,b=cursor+n)
        cursor+=n
    require(cursor==previous["frames"],"总帧数不匹配。")
    kills={str(k):c["a"]+c["moments"][str(k)] for c in edit["clips"] for k in c["hits"]}
    require(kills==previous["kills"],"击杀位置有变化。")
    overlays=previous["overlays"]
    require(len(edit["overlays"])==len(overlays),"卡面或字效缺失。")
    for o,r in zip(edit["overlays"],overlays):
        require((o["kind"],o["text"])==(r["kind"],r["text"])
                and type(r["start"]) is int and type(r["n"]) is int and 0<=r["start"]<=cursor-r["n"]
                and abs(r["start"]-o["start"])<=3 and abs(r["n"]-o["n"])<=3,
                "字效或卡面与对照时间线不符。")
        o.update(start=r["start"],n=r["n"])
    edit.update(frames=cursor,seconds=cursor/120,kills=kills,replaced=list(replace))
