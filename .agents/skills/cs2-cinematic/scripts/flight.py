"""Bind a POV-to-POV move to an output clock. All planning checks use stdlib only."""
from __future__ import annotations

from itertools import pairwise
import math

from cutlist import RATE, FPS, require
import director as d


def clock(spec, start, end):
    """Sample game time at *output* frame boundaries, including the exclusive end."""
    require(isinstance(spec,dict) and set(spec) in ({"seconds"}, {"seconds","ticks"}),
            "穿梭镜头需指定秒数，可附逐帧 Tick 表。")
    seconds=spec["seconds"]
    require(type(seconds) in (float,int) and 0 < seconds <= 60 and end>start,
            "穿梭时长或采集范围无效。")
    n=round(seconds*FPS)
    require(n>=2 and abs(n-seconds*FPS)<1e-6,"穿梭时长必须对应整数输出帧。")
    if "ticks" in spec:
        ticks=spec["ticks"]
        require(isinstance(ticks,list) and len(ticks)==n+1 and
                all(type(t) in (float,int) and start<=t<=end for t in ticks)
                and ticks[0]==start and ticks[-1]==end, "穿梭时间表与入剪边界或时长不一致。")
    else:
        # End at 1x on both sides. Put the excess game time into a smooth middle plateau.
        mean=(end-start)/RATE/seconds
        ramp=.2
        def area(x):
            if x>1-ramp:
                return 1-ramp-area(1-x)
            if x>=ramp:
                return x-ramp/2
            return (x-ramp*math.sin(math.pi*x/ramp)/math.pi)/2
        ticks=[start+RATE*seconds*(i/n+(mean-1)*area(i/n)/(1-ramp)) for i in range(n+1)]
        ticks[0],ticks[-1]=start,end
    speeds=[(b-a)*FPS/RATE for a,b in pairwise(ticks)]
    require(min(speeds)>=.6-1e-6 and max(speeds)<=2.2+1e-6,
            "穿梭变速超出 0.6 至 2.2 倍范围，请调整成片时长或飞行区间。")
    require(abs(speeds[0]-1)<.08 and abs(speeds[-1]-1)<.08 and
            all(abs(a-b)<.08 for a,b in pairwise(speeds)), "穿梭镜头首尾须接近原速，变速不能突跳。")
    return ticks


def endpoint(s,t):
    row=next((p for track in s["tracks"] if track["id"]==s["target"]
              for p in track["points"] if p["tick"]==t and p["alive"]),None)
    require(row and row.get("yaw") is not None and row.get("pitch") is not None,
            s["id"]+" 缺少主角边界位置与朝向，无法匹配第一人称。")
    x,y,z=row["xyz"]
    eye=[x,y,z+64-18*row.get("duck",0)]
    pitch=math.radians(row["pitch"])
    aim=d.move(eye,row["yaw"],300*math.cos(pitch),-300*math.sin(pitch))
    return d.key(t,eye,aim,90)


def validate_sequence(plan, shots):
    """Only explicitly chosen inserts change the rules of a regular storyboard."""
    active=[s for s in shots if s["level"]!="optional"]
    by_id={s["id"]:s for s in plan["shots"]}
    prev_hits=set()
    for i,s in enumerate(active):
        sid=s["id"]
        p=s.get("post",{})
        if "ambience" in p:
            r=p["ambience"]
            a=r["start_tick"]
            b=a+r["ms"]*RATE/1000
            require(any(c["id"]==r["shot"] and c["kind"]=="pov" for c in active)
                    and plan["round_start"]<=a<b<=plan["round_end"]
                    and not any(a<=k["tick"]<b for k in plan["kills"]),
                    sid+" 环境底声须从本回合已选主视角取样，避开击杀。")
        if "replay_audio" in p:
            lo,hi=p.get("trim",[s["window"][0],s["window"][1]+1])
            hits=[k["tick"] for k in plan["kills"] if lo<=k["tick"]<hi]
            require(len(hits)>=2 and set(hits)<=prev_hits and hits==by_id[sid].get("replay_ticks",hits)
                    and s.get("camera",{}).get("move")=="locked",
                    sid+" 俯侧回放要锁定机位，先用第一人称完整呈现对应多杀。")
        if "tail_audio" in p:
            require(i==len(active)-1, sid+" 原速枪尾只用于末镜。")
        if s["kind"]=="pov" and s["protection"]:
            prev_hits.update(s["protection"]["ticks"])
        if "flight" not in p:
            continue
        lo,hi=p["trim"]
        cam=s.get("camera",{})
        require(0<i<len(active)-1 and cam.get("move")=="locked" and
                s["target"]==plan["player"]["id"] and not s["protection"] and
                not any(lo<=k["tick"]<hi for k in plan["kills"]),
                sid+" 穿梭要锁定转点机位，前后保留主视角，不跨击杀。")
        frames=len(clock(p["flight"],lo,hi))-1
        require(s.get("estimate_frames") in (None,frames),sid+" 穿梭预计帧数与时间表冲突。")
        for other,t,k,j in ((active[i-1],lo,1,0),(active[i+1],hi,0,-1)):
            edge=cam["keys"][j]
            require(other["kind"]=="pov" and other["target"]==s["target"] and
                    "trim" in other.get("post",{}) and other["post"]["trim"][k]==t,
                    sid+" 前后须为同一选手的第一人称，并精确指定相接的 trim。")
            expected=endpoint(by_id[sid],t)
            def axis(key):
                u,v=key["xyz"],key["look_at"]
                return [(b-a)/math.dist(u,v) for a,b in zip(u,v)]
            require(edge["tick"]==t and math.dist(edge["xyz"],expected["xyz"])<3 and
                    math.dist(axis(edge),axis(expected))<.04 and abs(edge["fov"]-90)<1.5
                    and abs(edge.get("roll",0))<1, sid+" 离身或归位没有对准主角眼位、朝向或视场角。")


def exposures(item,start,count,locks):
    """Return source-frame edges, native sound anchors and motion protection."""
    import numpy as np
    rate=item["fps"]
    p=item["post"]
    a,b=p["trim"]
    require(rate in (240,480) and abs(start-a)<=RATE/rate/2+.001 and
            abs(start+count*RATE/rate-b)<=RATE/rate/2+.001,
            "穿梭须用同一条原片连续覆盖完整区间。")
    ticks=np.asarray(clock(p["flight"],a,b),float)
    edges=(ticks-a)*count/(b-a)
    edges[-1]=float(count)
    require(np.all((np.diff(edges)>=1)&(np.diff(edges)<14)), "穿梭原片采样速度越界。")
    guards,events=[],[]
    mask=np.zeros(count,dtype=bool)
    for t,name,pre,after in locks:
        if not start<=t<start+count*RATE/rate:
            continue
        require(name not in ("fire","kill"),"穿梭区间出现主角开火或击杀，请先回到主视角。")
        # Time-lock real sound transients without changing the reviewed camera trajectory.
        x=round((t-start)*48000/RATE)
        guards.append([max(0,x-48),min(round(count*48000/rate),x+48)])
        events.append([name,t])
        mask[max(0,round((t-pre-start)*rate/RATE)):round((t+after-start)*rate/RATE)]=True
    return edges,sorted(guards),events,mask
