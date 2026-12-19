"""Plan frame-accurate edits using half-open intervals. No process or filesystem access."""
from __future__ import annotations
import math
from bisect import bisect_right

FPS=120
RATE=64


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def speed_curve(count,rate,kind,targets,importance):
    """Integrate inverse speed on the raw frame grid, then invert for exposure edges."""
    base={"clutch":1.06,"identity":.8,"rotate":1.45,"finish":1.12,"runner":.78,
          "flash_low":.83,"blinded":.68,"ally_fall":1.22,"opponent":1.28,
          "objective":1.23,"shoulder":1.02}.get(kind,1.06)
    # The speed limit follows source fps, including the slowest part of a ramp.
    floor=FPS/rate
    pace=[0.]
    for i in range(count):
        x=(i+.5)/count
        edge=max(0,1-min(x,1-x)*4)
        speed=base*(1+(.10 if kind=="finish" else .31)*edge**2)
        if kind=="runner":
            speed*=1.25-.55*x
        if kind=="finish":
            speed*=1.25-.55*x
        if kind=="identity":
            speed*=.85
        if targets:
            dist=min(abs(i+.5-v) for v in targets)/rate
            hit=math.exp(-(dist/(.17 if importance else .12))**2)
            speed=speed*(1-hit)+max(floor,.30 if importance else .59)*hit
        pace.append(pace[-1]+min(.999999,FPS/(rate*speed)))
    n=min(count,max(1,round(pace[-1])))
    if n==count:
        return list(range(n+1))
    # Enforce a minimum of one input frame even after rounding the output duration.
    edges=[0.]
    for j in range(1,n):
        mark=pace[-1]*j/n
        k=bisect_right(pace,mark)-1
        v=k+(mark-pace[k])/(pace[k+1]-pace[k])
        edges.append(min(count-(n-j),max(edges[-1]+1,v)))
    edges.append(float(count))
    require(all(.9999<=b-a<14 for a,b in zip(edges,edges[1:])),"采样速度超出范围。")
    return edges


def desired(shot,has,shots,sources=None):
    """Trim overlapping cover shots and establish a single owner for each kill."""
    a,b=shot["in_tick"],shot["out_tick"]+1
    kind=shot["kind"]
    t=shot["event_tick"]
    hits=shot.get("kill_ticks",[])
    if kind=="pov" and hits:
        a=max(a,t-62)
        b=min(b,hits[-1]+(60 if shot.get("post_roll") else 44))
        for other in shots:
            if not has(other):
                continue
            if other["kind"]=="runner":
                first=other["before_hit"]
                if first==t:
                    a=max(a,min(t-12,other["out_tick"]+1))
                elif hits[-1]<first<=hits[-1]+115:
                    b=min(b,hits[-1]+23)
            if other["kind"]=="shoulder" and other["event_tick"]==t:
                a=max(a,t-24)
            if other["kind"]=="flash_low" and 0<=t-other["event_tick"]<=50:
                a=max(a,min(t-12,other["event_tick"]-3))
        nxt=[x["kill_ticks"][0] for x in shots if x.get("kill_ticks") and x["kill_ticks"][0]>hits[-1]]
        prev=[x["kill_ticks"][-1] for x in shots if x.get("kill_ticks") and x["kill_ticks"][-1]<t]
        if nxt:
            b=min(b,(hits[-1]+min(nxt))//2+1)
        if prev:
            a=max(a,(t+max(prev))//2+1)
        # Consecutive POV kills from a single take share the same cut point.
        # Do not skip the turn or the spray transfer between nearby opponents.
        def shared(other):
            if not sources:
                return False
            x,y=sources[other["id"]],sources[shot["id"]]
            return len(x)==len(y)==1 and x[0]["path"]==y[0]["path"] and "lo" not in x[0] and "lo" not in y[0]
        sequence=[x for x in shots if has(x)]
        i=sequence.index(shot)
        if i>0:
            earlier=sequence[i-1]
            if earlier.get("kill_ticks") and shared(earlier) and t-earlier["kill_ticks"][-1]<=160:
                a=max(shot["in_tick"],(t+earlier["kill_ticks"][-1])//2+1)
        if i+1<len(sequence):
            later=sequence[i+1]
            if later.get("kill_ticks") and shared(later) and later["kill_ticks"][0]-hits[-1]<=160:
                b=(hits[-1]+later["kill_ticks"][0])//2+1
        low,high=shot["protect_cut"]
        a,b=min(a,low),max(b,high+1)
    elif kind=="runner":
        first=shot["before_hit"]
        prev=[x["kill_ticks"][-1] for x in shots if x.get("kill_ticks") and x["kill_ticks"][-1]<first]
        if prev:
            a=max(a,max(prev)+23)
        b=min(b,first-12)
    elif kind=="shoulder" and any(x.get("kill_ticks") and x["event_tick"]==t and has(x) for x in shots):
        b=min(b,t-24)
    elif kind=="blinded":
        a=max(a,t+5)
        b=min(b,t+44)
    elif kind=="flash_low":
        b=min(b,t+5)
    elif kind=="ally_fall":
        a=max(a,t-43)
        b=min(b,t+23)
    elif kind=="identity":
        shoulders=[x["in_tick"] for x in shots if x["kind"]=="shoulder" and has(x) and t<x["in_tick"]<b]
        if shoulders:
            b=min(shoulders)
    elif kind=="opponent":
        a=max(a,t+16)
    elif kind=="finish":
        a=max(a,b-152)
    elif kind=="rotate":
        prior=[x["kill_ticks"][-1] for x in shots if x.get("kill_ticks") and x["kill_ticks"][-1]<t]
        if prior:
            a=max(a,max(prior)+44)
        b=min(b,t+410)
    return a,b


def assemble(plan,sources,rhythm=None,board=None):
    require(plan["schema"]=="cs2-capture-plan/1" and plan["tick_rate"]==RATE,
            "仅支持 64 Tick 录制计划。")
    shots=plan["shots"]
    if board is not None:
        import post
        require(rhythm is not None, "分镜后期不支持旧版拉伸。")
        shots=post.decisions(plan,board)
        sources={s["id"]:sources[s["id"]] for s in shots
                 if s["edit_choice"]["level"]!="optional" and sources.get(s["id"])}
    kills=[k["tick"] for k in plan["kills"]]
    has=lambda s: bool(sources.get(s["id"]))
    available=[s for s in shots if has(s)]
    skip=[]
    clips=[]
    cursor=0
    ownership={}
    for s in shots:
        kind=s["kind"]
        sid=s["id"]
        t=s["event_tick"]
        if not has(s):
            skip.append([sid,"未导入"])
            continue
        if board is None and kind=="pov" and not s.get("kill_ticks") and any(
            x["kind"] in ("objective","finish") and x["event_tick"]==t for x in available):
            skip.append([sid,"拆包节点已选用第三人称"])
            continue
        if board is None and kind=="objective" and any(x["kind"]=="finish" and x["event_tick"]==t for x in available):
            skip.append([sid,"结尾已选用面部特写"])
            continue
        hits=s.get("kill_ticks",[])
        if board is not None:
            hits=(s["edit_choice"]["protection"] or {}).get("ticks",[])
        elif kind=="shoulder":
            hits=[k for p in shots if p.get("kill_ticks") and p["event_tick"]==t and not has(p)
                  for k in p["kill_ticks"]]
        a,b=desired(s,has,shots,sources)
        if board is not None and hits and kind=="shoulder":
            b=max(b,s["edit_choice"]["protection"]["interval"][1]+1)
        a,b=s.get("edit_in",a),s.get("edit_out",b)
        for item in sources[sid]:
            rate=item["fps"]
            origin=item["origin"]
            require(rate in (240,480) and isinstance(item["usable"],int),"需要 240/480 fps 的原始素材。")
            lo,hi=item.get("lo",a),item.get("hi",b)
            if "edit_in" in s:
                lo=max(lo,s["edit_in"])
            if "edit_out" in s:
                hi=min(hi,s["edit_out"])
            require(math.isfinite(lo) and math.isfinite(hi) and math.isfinite(origin),"无效的素材时间。")
            first=max(0,round((lo-origin)*rate/RATE))
            end=min(item["usable"],round((hi-origin)*rate/RATE))
            n0=end-first
            if n0<rate*.12:
                skip.append([sid,"可用片段过短"])
                continue
            require(n0<=rate*62,"单镜头过长。")
            start=origin+first*RATE/rate
            stop=origin+end*RATE/rate
            if hits:
                protect=next(x["protect_cut"] for x in shots if x.get("kill_ticks")==hits)
                require(start<=protect[0]+.75 and stop>=protect[1]-.75,
                        sid+" 缺少连续击杀保护区间，请补齐原始素材。")
                require(not any(k in ownership for k in hits),"同一击杀被重复编排。")
            targets=hits or ([t] if kind in ("ally_fall","flash_low") and start<=t<stop else [])
            marks=[(k-start)*rate/RATE for k in targets]
            if rhythm is not None:
                # Collect all selected shots before solving the shared clock.
                clips.append(dict(shot=sid,kind=kind,title=s["title"],source=item["label"],
                             origin=origin,first=first,count=n0,fps=rate,lo=start,hi=stop,
                             hits=hits,moments=dict.fromkeys(map(str,targets)),
                             path=item["path"],legacy="lo" in item))
                ownership.update(dict.fromkeys(hits))
                continue
            edges=speed_curve(n0,rate,kind,marks,bool(hits) or kind=="flash_low")
            n=len(edges)-1
            moments={str(k):min(n-1,max(0,bisect_right(edges,m)-1)) for k,m in zip(targets,marks)}
            for k in hits:
                ownership[k]=cursor+moments[str(k)]
            clips.append(dict(shot=sid,kind=kind,title=s["title"],source=item["label"],
                         origin=origin,first=first,count=n0,fps=rate,lo=start,hi=stop,
                         a=cursor,b=cursor+n,n=n,hits=hits,moments=moments,edges=edges,
                         path=item["path"],legacy="lo" in item))
            cursor+=n
    missing=[k for k in kills if k not in ownership]
    require(not missing,"以下击杀缺少完整素材，未导出："+str(missing))
    if rhythm is not None:
        from sequence import reflow
        if board is not None:
            post.bind(clips,shots)
        cursor,ownership=reflow(clips,rhythm)
    require(clips and cursor>0,"没有可用素材。")
    require(list(ownership)==kills,"击杀顺序或数量异常。")
    overlays=[]
    opening=[c for c in clips if c["kind"]=="clutch"]
    identity=[c for c in clips if c["kind"]=="identity"]
    label=plan["highlights"].get("clutch_state")
    if opening and label in {"1v"+str(k) for k in range(1,6)}:
        last=opening[-1]["b"]
        n=min(269,last-opening[0]["a"]-3)
        if n>=95:
            overlays.append(dict(kind="clutch",text=label,start=last-n-2,n=n))
    approach=next((c for c in clips if c["kind"]=="approach"),None)
    multi=plan["highlights"].get("multikill")
    if not label and approach and multi in ("3K","4K","5K") and multi==str(len(kills))+"K":
        n=min(174,approach["n"]-16)
        if n>=102:
            overlays.append(dict(kind="multikill",text=multi,start=approach["a"]+(approach["n"]-n)//2,n=n))
    if identity:
        start=identity[0]["a"]+3
        last=identity[0] if identity[0]["n"]>=120 else identity[-1]
        if rhythm is not None:
            last=next(x for x in reversed(identity) if x["sequence"]["id"]==identity[0]["sequence"]["id"])
        n=min(226,last["b"]-start-3)
        if n>=96:
            overlays.append(dict(kind="card",text=plan["card"],start=start,n=n))
    if board is not None:
        overlays=post.overlays(board,clips,overlays,cursor)
    if len(overlays)>1:
        require(overlays[0]["start"]+overlays[0]["n"]<=overlays[1]["start"],"标题与卡面时间冲突。")
    report=dict(schema="cs2-edit/1",sha256=plan["sha256"],round=plan["round"],fps=FPS,shutter=270,
                frames=cursor,seconds=cursor/FPS,kills=ownership,skipped=skip,overlays=overlays,clips=clips)
    if rhythm is not None:
        report["rhythm"]=rhythm.summary(clips)
    if board is not None:
        report["storyboard"]={k:board[k] for k in ("version","digest","mode","graphics")}
        angles=sorted({c["post"].get("shutter",270) for c in clips})
        report["shutter"]=angles[0] if len(angles)==1 else "per-shot"
    return report
