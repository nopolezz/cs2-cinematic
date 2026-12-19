"""Turn the selected extra coverage and the director's local waypoints into an offline draft."""
from __future__ import annotations
import argparse
from bisect import bisect_right
import math
from pathlib import Path
import sys

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from cutlist import require, FPS
import director as d
import flight
import projection
import storyboard as sb


def spline(t,row):
    """Shape-preserving cubic between authored stops, with no per-axis overshoot."""
    x,y=zip(*row)
    j=max(0,min(len(x)-2,bisect_right(x,t)-1))
    def slope(i):
        if i in (0,len(x)-1):
            return 0.
        a=(y[i]-y[i-1])/(x[i]-x[i-1])
        b=(y[i+1]-y[i])/(x[i+1]-x[i])
        return 2*a*b/(a+b) if a*b>0 else 0.
    span=x[j+1]-x[j]
    u=min(1,max(0,(t-x[j])/span))
    return (y[j]+(y[j+1]-y[j])*u*u*(3-2*u)+
            span*u*(1-u)*((1-u)*slope(j)-u*slope(j+1)))


def xyz(v):
    require(isinstance(v,list) and len(v)==3 and all(type(a) in (int,float) and abs(a)<=65536 for a in v),
            "航点需给出有效的三维坐标。")
    return v


def flight_keys(s, route):
    """Author in presentation seconds, invert the same clock used at final exposure."""
    sb.only(route,{"seconds","points","ticks"},"穿梭路线")
    spec={k:v for k,v in route.items() if k!="points"}
    start,end=s["in_tick"],s["out_tick"]
    grid=flight.clock(spec,start,end)
    points=route.get("points")
    require(isinstance(points,list) and 2<=len(points)<=96,"请按本次地图走向指定航点。")
    nodes=[]
    def append(at,eye,aim,fov,roll):
        require(math.dist(eye,aim)>1 and type(fov) in (int,float) and 5<=fov<=150
                and type(roll) in (int,float) and abs(roll)<=180,"穿梭方向或视角无效。")
        yaw=d.bearing(eye,aim)
        if nodes:
            prev=nodes[-1][1][3]
            yaw=prev+d.angle(yaw,prev)
        tilt=math.degrees(math.atan2(aim[2]-eye[2],math.dist(eye[:2],aim[:2])))
        nodes.append((at,[*eye,yaw,tilt,fov,roll]))
    first,last=(flight.endpoint(s,t) for t in (start,end))
    append(0,first["xyz"],first["look_at"],90,0)
    for p in points:
        sb.only(p,{"at","xyz","look_at","fov","roll"},"航点")
        at=p["at"]
        require(type(at) in (float,int) and nodes[-1][0]<at<spec["seconds"],"航点秒数须严格递增且在镜头内部。")
        aim=p["look_at"]
        if aim in ("hero","opponent"):
            who=s["target"] if aim=="hero" else s["focus"]
            samples=next(k["points"] for k in s["tracks"] if k["id"]==who)
            state,reason=projection.sample(samples,grid[round(at*FPS)])
            require(state is not None,"航点没有相应角色的有效样本 "+str(reason))
            pos,_,duck=state
            aim=d.move(pos,0,0,46-15*duck)
        append(at,xyz(p["xyz"]),xyz(aim),p.get("fov",80),p.get("roll",0))
    append(spec["seconds"],last["xyz"],last["look_at"],90,0)
    # Reserve an integer game key for each waypoint, then fill at up to ~16 Hz.
    stops={round(grid[round(t*FPS)]) for t,_ in nodes}
    require(len(stops)==len(nodes),"航点过密，多个位置落在同一游戏 Tick。")
    step=max(4,math.ceil((end-start)/(256-len(stops))))
    columns=[[(t,v[i]) for t,v in nodes] for i in range(7)]
    keys=[]
    for tick in sorted(stops|set(range(start,end,step))):
        k=min(len(grid)-2,bisect_right(grid,tick)-1)
        t=(k+(tick-grid[k])/(grid[k+1]-grid[k]))/FPS
        x,y,z,yaw,tilt,fov,roll=[spline(t,c) for c in columns]
        m=math.radians(tilt)
        eye=[x,y,z]
        aim=d.move(eye,yaw,300*math.cos(m),300*math.sin(m))
        keys.append(d.key(tick,eye,aim,fov,roll))
    keys[0],keys[-1]=first,last
    return keys,spec


def replay_keys(s,side,kills):
    """Frame both sides using the actual victims immediately before each death."""
    hero=d.track(s,s["target"])
    beats=[]
    victims={k["tick"]:k["actor"]["id"] for k in kills}
    for tick in s["replay_ticks"]:
        who=victims[tick]
        person=d.track(s,who)
        a=next((x["xyz"] for x in hero if x["tick"]==tick),None)
        b=next((x["xyz"] for x in reversed(person) if 0<tick-x["tick"]<=6),None)
        require(a is not None and b is not None,"回放缺少同一击杀两端的有效位置。")
        beats.append((tick,a,b))
    require(len(beats)==len(s["replay_ticks"])>=2,"回放对手和击杀次数不符。")
    start,end=s["in_tick"],s["out_tick"]
    columns=[[(t,(*a,*b)[i]) for t,a,b in beats] for i in range(6)]
    yaw=d.bearing(*beats[0][1:])+side*90
    step=max(4,math.ceil((end-start)/(254-len(beats))))
    for zoom in (1.,1.2,1.5,1.9):
        keys=[]
        for t in sorted({start,end,*(k for k,_,_ in beats),*range(start,end,step)}):
            pts=[spline(t,c) for c in columns]
            a,b=pts[:3],pts[3:]
            focus=d.move(d.mix(a,b,.55),0,0,38)
            radius=zoom*max(280,.51*math.dist(a,b))
            u=(t-start)/(end-start)
            eye=d.move(focus,yaw+side*(u-.5)*18,radius*.78,radius*.79)
            keys.append(d.key(t,eye,focus,82))
        def visible(t,a,b):
            cam=projection.at_tick(keys,t)
            pixels=[cam.pixel(d.move(v,0,0,h)) for v in (a,b) for h in (0,72)]
            return all(p and 85<p[0]<1835 and 60<p[1]<1020 for p in pixels)
        if all(visible(*beat) for beat in beats):
            return keys
    raise ValueError("俯侧回放无法保持双人同框，请换边或手工锁定机位。")


def draft(plan,route=None,side=1):
    shots=plan["shots"]
    extras={s["coverage"]:s for s in shots if s.get("coverage")}
    require(extras and ("flight" in extras)==(route is not None),"请核对候选镜头与穿梭路线是否配套。")
    changes={}
    groups=[s for s in shots if s.get("kill_ticks")]
    def locked(s,keys):
        return dict(move="locked",sha256=plan["sha256"],shot=s["id"],keys=keys)
    def pov(s):
        return changes.setdefault(s["id"],dict(level="required",post=dict(
            trim=[s["in_tick"],s["out_tick"]+1],pace=[[0,1],[1,1]])))
    if "replay" in extras:
        s=extras["replay"]
        owner=next(x for x in groups if x["kill_ticks"]==s["replay_ticks"])
        pov(owner)["direct_next"]=s["id"]
        changes[s["id"]]=dict(level="required",camera=locked(s,replay_keys(s,side,plan["kills"])),
            action="先看完整第一人称，再从高位依次交代三维站位与命中",
            framing="主角和当次对手同框，复看屋檐、烟雾和招牌遮挡",
            movement="连续斜俯滑行，重心依次移向交火位置",speed="交火原速，空档提速",
            audio="用回放机位原声，降低 12 dB，保留弹着和环境空间感",
            post=dict(trim=[s["in_tick"],s["out_tick"]+1],gain_db=-12,replay_audio="perspective",
                      pace=[[0,1],[.15,2.05],[.85,2.05],[1,1]]))
    if "flight" in extras:
        s=extras["flight"]
        keys,spec=flight_keys(s,route)
        i=s["flight_after"]
        before=extras.get("bridge") or next(x for x in groups if x["kill_ticks"][-1]==plan["kills"][i-1]["tick"])
        after=next(x for x in groups if x["kill_ticks"][0]==plan["kills"][i]["tick"])
        pov(before)["post"]["trim"][1]=s["in_tick"]
        pov(before)["direct_next"]=s["id"]
        pov(after)["post"]["trim"][0]=s["out_tick"]
        a,b=s["in_tick"],s["out_tick"]
        changes[s["id"]]=dict(level="required",camera=locked(s,keys),direct_next=after["id"],
            entry="贴合主角眼位，从肩后拉开",exit="沿视线回到主角眼位，留出原速预瞄",
            movement="按当前地图可通行路线飞向对手，跟随其移动，再回到主角",
            framing="离身和归位对齐第一人称，中段转交对手，检查拐角净距",
            speed="在成片时间上设计镜头，单独变换游戏进程",audio="脚步和道具保留原速，空档自然淡出",
            estimate_frames=round(spec["seconds"]*FPS),
            post=dict(trim=[a,b],flight=spec,shutter=270,motion=.85,gain_db=-7))
    # Keep unrelated optional shots out of the draft. Never silently move required actions.
    planned=[x for x in shots if x["priority"]=="A" or x["id"] in changes]
    if planned[-1]["id"]==groups[-1]["id"]:
        last=changes.setdefault(groups[-1]["id"],{})
        last.setdefault("post",{}).update(tail_audio="natural",fade_ms=160)
    gfx={"title":None}
    first=planned[0]
    if plan["card"] and first.get("kill_ticks") and first["event_tick"]-first["in_tick"]>=64:
        n=min(192,round((first["event_tick"]-first["in_tick"])*FPS/64)-30)
        if first["id"] not in changes:
            pov(first)
        else:
            changes[first["id"]]["post"].setdefault("trim",[first["in_tick"],first["out_tick"]+1])
        gfx["design"]={"card":{"shot":first["id"],"offset":3,"frames":n}}
    else:
        gfx["card"]=None
    order=[x["id"] for x in planned]
    order += [x["id"] for x in shots if x["id"] not in order]
    return sb.build(plan,{"order":order,"shots":changes,"graphics":gfx},
                    note="多杀回看或转点穿梭初案，须复核通行路线、主体遮挡和包装。")


def main():
    p=argparse.ArgumentParser(description="生成当前回合的俯侧回放与穿梭镜头初案，仅离线。")
    p.add_argument("plan",type=Path)
    p.add_argument("--route",type=Path)
    p.add_argument("--side",choices=("left","right"),default="left")
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    plan=sb.read(args.plan)
    board=draft(plan,sb.read(args.route) if args.route else None,1 if args.side=="left" else -1)
    sb.check(plan,board)
    print("离线初案",sb.save(args.out or args.plan.parent/"storyboards",board)/"index.html")


if __name__=="__main__":
    try:
        main()
    except (ValueError,KeyError,TypeError,IndexError,StopIteration,OSError,OverflowError) as exc:
        sys.exit("请先核对候选、角色轨迹与航点。"+str(exc))
