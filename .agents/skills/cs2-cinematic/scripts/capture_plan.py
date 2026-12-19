"""Generate data only. No console scripts, game launch, capture or filesystem access."""
from __future__ import annotations
import math
from itertools import accumulate
from demo_index import UTIL, RoundTrack, clean, enemy_kill, need, opponent, select_player, select_round

def actor(e):
    return e.get("actor",{}).get("id")

def camera_keys(kind,tracks,subject,focus,point,height,start,end):
    """Sparse world-space suggestions. Source pitch is negative when looking up."""
    by_id={part["id"]:[s for s in part["points"] if s["alive"]] for part in tracks}
    main=by_id.get(subject,[])
    if kind=="pov" or not main:
        return []
    facing=math.radians(main[0]["yaw"] or 0)
    dx=main[-1]["xyz"][0]-main[0]["xyz"][0]
    dy=main[-1]["xyz"][1]-main[0]["xyz"][1]
    if math.hypot(dx,dy)>28 and kind in ("clutch","runner","rotate","identity"):
        facing=math.atan2(dy,dx)
    # Anchor side-on moves in world space so the camera doesn't turn with every mouse flick.
    def offset(base,along,side,z):
        return [base[0]+along*math.cos(facing)-side*math.sin(facing),
                base[1]+along*math.sin(facing)+side*math.cos(facing),base[2]+z]
    def closest(samples,t):
        return min(samples,key=lambda s:abs(s["tick"]-t))["xyz"]
    prior=None
    keys=[]
    for t in sorted({start,(start+end)//2,end}):
        k=(t-start)/(end-start)
        pos=closest(main,t)
        aim=offset(pos,0,0,52)
        if kind in ("opponent","shoulder"):
            eye=offset(pos,-86+26*k,34,height)
            if by_id.get(focus):
                dst=offset(closest(by_id[focus],t),0,0,48)
                aim=[a*.25+b*.75 for a,b in zip(aim,dst)]
            else:
                aim=offset(pos,150,0,54)
        elif kind in ("flash_low","utility") and point:
            base=point
            x,y=pos[0]-base[0],pos[1]-base[1]
            dist=max(1,math.hypot(x,y))
            eye=[base[0]-(132*x+32*y)/dist,base[1]-(132*y-32*x)/dist,base[2]+height]
            aim=[a*(.6-.45*k)+b*(.4+.45*k) for a,b in zip(base,aim)]
        elif kind in ("blinded","finish","objective"):
            close=kind=="finish"
            eye=offset(pos,(81-28*k) if close else (110-19*k),16 if close else 66-26*k,height)
            aim=offset(pos,5,0,63 if close else 32 if kind=="objective" else 57)
        elif kind=="rotate":
            eye=offset(pos,-152+150*k,117,height)
        elif kind in ("runner","ally_fall"):
            eye=offset(closest(main,(start+end)//2),-30+60*k,153,height)
        else:
            eye=offset(pos,53-106*k,146-22*k,height)
        x,y,z=[b-a for a,b in zip(eye,aim)]
        yaw=math.degrees(math.atan2(y,x))
        if prior is not None:
            yaw=prior+(yaw-prior+180)%360-180
        prior=yaw
        keys.append({"tick":t,"xyz":[round(v,2) for v in eye],
                     "pitch":round(-math.degrees(math.atan2(z,max(.1,math.hypot(x,y)))),2),
                     "yaw":round(yaw,2),"look_at":[round(v,2) for v in aim]})
    return keys

def cluster(events,track,gap):
    groups=[]
    for e in events:
        if not groups or track.time(e["tick"])-track.time(groups[-1][-1]["tick"])>gap:
            groups.append([])
        groups[-1].append(e)
    return groups

def flash_links(events,who,track):
    out=[]
    for e in events:
        if e["kind"]!="flashbang_detonate" or actor(e)!=who:
            continue
        t=e["tick"]
        victims=[z for z in events if z["kind"]=="player_blind" and z.get("attacker",{}).get("id")==who
                 and z.get("entityid") is not None and z["entityid"]==e.get("entityid")
                 and abs(z["tick"]-t)<=2 and opponent(z["attacker"],z.get("actor",{}))
                 and z.get("seconds",0)>0]
        throws=[z for z in events if z["kind"]=="utility_throw" and actor(z)==who and
                z["weapon"]=="flashbang" and 0<track.time(t)-track.time(z["tick"])<3.5]
        out.append({"tick":t,"throw_tick":throws[0]["tick"] if len(throws)==1 else None,
                    "position":e.get("position"),"victims":[{"id":actor(z),"name":z["actor"]["name"],
                    "seconds":z["seconds"]} for z in victims]})
    return out

# Desired framing relative to subjects, not collision-tested camera coordinates.
CAMERAS={
 "ally_fall":(46,58,"阵亡队友侧后方，保留枪线方向"),
 "opponent":(50,60,"从对手背后建立交火关系"),
 "clutch":(42,34,"低位侧移，中央预留残局字效"),
 "identity":(38,60,"人物侧面，左下角留给选手卡面"),
 "shoulder":(57,65,"越肩，焦点由肩部转向命中目标"),
 "flash_low":(59,10,"贴地同框拍摄落点与对手，起爆时移焦后景"),
 "blinded":(36,62,"对手侧前方，检查遮眼动作，避免主视角强制白屏"),
 "runner":(42,44,"横向交代下一名对手进入枪线的过程"),
 "objective":(40,40,"下包或拆包起手与手部近景"),
 "rotate":(55,44,"从门框或掩体侧面交代转点"),
 "finish":(28,65,"正面缓推至面部，留片尾余量"),
 "utility":(58,32,"道具与作用区域同框"),
 "approach":(53,35,"展示绕行方向，低位斜拍并预留中央多杀动画空间"),
 "reverse":(48,53,"从下一名对手一侧建立反打方向，命中前切回第一人称"),
 "switch":(46,50,"从人物侧面拍摄持枪变化，接下一段交火"),
 "pov":(None,None,"原生准星和击杀信息，命中前后保持连续")
}

def coverage_groups(kills,track,replay,flight_after):
    """A replay never gets kill ownership. Its original POV is one continuous shot."""
    groups=cluster(kills,track,.48)
    borders=list(accumulate(map(len,groups),initial=0))
    if replay is not None:
        need(isinstance(replay,(tuple,list)) and len(replay)==2 and all(type(x) is int for x in replay)
             and 1<=replay[0]<replay[1]<=len(kills),"回放需指定至少两次连续击杀，序号从 1 开始。")
        a,b=replay[0]-1,replay[1]
        need(a in borders and b in borders,"回放不能切断连杀组，请包含完整连杀。")
        groups[borders.index(a):borders.index(b)]=[kills[a:b]]
    if flight_after is not None:
        need(type(flight_after) is int and 1<=flight_after<len(kills),"穿梭起点必须有下一次击杀，序号从 1 开始。")
        need(flight_after in borders and not (replay and replay[0]<=flight_after<replay[1]),
             "穿梭不能切断连杀组或连续回放区间。")
    return groups

def next_fire(parser,pid,start,stop):
    # The ordinary event index only keeps grenade throws, not the gunfire we need here.
    if not hasattr(parser,"parse_event"):
        return stop
    shots=parser.parse_event("weapon_fire")
    for r in shots.itertuples():
        if start<=r.tick<stop and str(r.user_steamid)==pid:
            weapon=clean(r.weapon).removeprefix("weapon_")
            if weapon not in UTIL and not weapon.startswith(("knife","bayonet")):
                stop=int(r.tick)
    return stop

def build(parser,meta,number,player,*,freeze=None,card=None,at=None,start=None,end=None,mode="elapsed",
          replay=None,flight_after=None):
    row=select_round(meta,number,freeze)
    person=select_player(meta,player)
    pid=person["id"]
    track=RoundTrack(parser,row,pid)
    need(not (at and start) and (not end or start),"--at 与 --start 互斥，--end 需要 --start。")
    hint=track.locate(at,mode) if at else None
    first,last=track.ticks[0],track.ticks[-1]
    initial=track.time(first)
    lo,hi=first,last
    if start:
        a=track.locate(start,mode)
        b=track.locate(end,mode) if end else a
        need(a<=b,"终点早于起点，请核对倒计时方向。")
        pad=3 if end else 10
        lo=track.at(track.time(a)-pad)
        hi=track.at(track.time(b)+pad)
    need(lo<hi,"有效时间段过短。")
    events=[e for e in row["events"] if lo<=e["tick"]<=hi]
    kills=[e for e in events if enemy_kill(e) and e["attacker"]["id"]==pid]
    deaths=[e for e in events if e["kind"]=="player_death" and actor(e)==pid]
    allies=[e for e in events if e["kind"]=="player_death" and actor(e)!=pid
            and actor(e) and e["actor"].get("team")==track.team]
    clutch=track.clutch()
    if clutch and not lo<=clutch["tick"]<=hi:
        clutch=None
    flashes=flash_links(events,pid,track)
    objectives=[e for e in events if e["kind"].startswith("bomb_")]
    notes=["第三人称机位由人物和道具轨迹估算，采集前须检查墙体遮挡、视线和视角锁定。",
           "受闪秒数来自 Demo 事件，不能推断画面完全变白的时长。"]
    if row["end"]!=last:
        notes.append("尾部时钟样本不完整，录制范围已限制到最后可读 Tick。")
    if mode=="demo" and (at or start):
        notes.append("整场时间按 Demo Tick 和实测采样率换算，不等同于外部播放器或转播时间。")
    if hint and kills and min(abs(track.time(hint)-track.time(k["tick"])) for k in kills)>12:
        notes.append("时间提示距离击杀较远，保留整回合相关镜头，请复核。")
    shots=[]
    def shift(tick,dt):
        return min(hi,max(lo,track.at(track.time(tick)+dt)))
    def add(kind,title,tick,target,before,after,*,through=None,focus=None,point=None,priority="B",fps=240,
            window=None,participants=(),**extra):
        stop=tick if through is None else through
        begin,finish=window or (shift(tick,-before),shift(stop,after))
        if finish<=begin:
            notes.append(title+" 没有足够时长，未生成镜头。")
            return
        if not target or target not in track.groups:
            notes.append(title+" 缺少可跟踪身份，已跳过。")
            return
        fov,height,direction=CAMERAS[kind]
        subjects=list(dict.fromkeys(x for x in [target,*participants,focus] if x))
        samples=[]
        keyframes=sorted({begin,tick,stop,finish,*(track.at(track.time(begin)+(track.time(finish)-track.time(begin))*j/4) for j in (1,2,3))})
        if kind!="pov":
            # Sample movement independently of the three suggested camera keys.
            stride=max(6,math.ceil((finish-begin)/180))
            keyframes=sorted(set(keyframes).union(range(begin,finish,stride)))
        if extra.get("coverage"):
            need(finish-begin+1<=60*track.rate,"单条素材超过 60 秒，请缩短回放或穿梭区间。")
            keyframes=range(begin,finish+1)
        for key in subjects:
            points=[s for t in keyframes if (s:=track.sample(key,t)) is not None]
            if points:
                samples.append({"id":key,"points":points})
        if not any(s["id"]==target for s in samples):
            notes.append(title+" 无位置样本，需复核。")
            return
        keys=camera_keys(kind,samples,target,focus,point,height,begin,finish)
        if kind!="pov" and not keys:
            notes.append(title+" 缺少存活状态下的位置，请手动复核机位。")
        shots.append({"id":f"S{len(shots)+1:02}","kind":kind,"title":title,"priority":priority,
                      "target":target,"focus":focus,"point":point,"fps":fps,"event_tick":tick,
                      "in_tick":begin,"out_tick":finish,"camera":{"fov_hint":fov,"height_hint":height,
                      "direction":direction,"keys":keys,"check_visibility":kind!="pov"},"tracks":samples,**extra})
        return shots[-1]
    # Build the edit beats separately from acquisition. Repeated POV beats can share one source.
    if clutch:
        t=clutch["tick"]
        setup=[x for x in allies if x["tick"]<=t+2][-3:]
        for d in setup:
            add("ally_fall","队友阵亡 · "+d["actor"]["name"],d["tick"],actor(d),.95,.55,
                focus=d.get("attacker",{}).get("id"))
        if setup:
            attacker=setup[-1].get("attacker",{}).get("id")
            if attacker and attacker!=pid:
                add("opponent","敌方反打角度",setup[-1]["tick"],attacker,.65,.65,focus=actor(setup[-1]))
        next_beat=next((k["tick"] for k in kills if k["tick"]>=t),hi)
        gap=track.time(next_beat)-track.time(t)
        add("clutch","残局建立",t,pid,.12,max(.6,min(2.4,gap*.5)),overlay="1v"+str(clutch["opponents"]),
            position="center")
        if gap>=2:
            add("identity","选手登场",shift(t,min(2.5,gap*.52)),pid,0,min(2.1,gap*.43),
                overlay=clean(card) or person["name"],position="lower_left")
        else:
            notes.append("残局建立后迅速交火，卡面另选空档，避免与 1vN 重叠。")
    elif kills:
        add("identity","选手登场",shift(kills[0]["tick"],-2.5),pid,1,.95,
            overlay=clean(card) or person["name"],position="lower_left")
        # Add context only when there is sufficient travel and an actual gap between fights.
        if len(kills)>=3:
            lead=kills[0]["tick"]
            early,late=shift(lead,-8.4),shift(lead,-4.3)
            v,w=track.sample(pid,early),track.sample(pid,late)
            if v and w and math.dist(v["xyz"],w["xyz"])>160 and late-early>=track.rate*1.5:
                add("approach","绕行接近交火区域",late,pid,2.45,0,
                    overlay=str(len(kills))+"K",position="center")
            if track.time(kills[1]["tick"])-track.time(lead)>3.4:
                add("reverse","下一名对手进入交火区域",shift(kills[1]["tick"],-1.75),
                    actor(kills[1]),.74,.66,focus=pid)
            for left,right in zip(kills,kills[1:]):
                if left.get("weapon")==right.get("weapon") or right["tick"]-left["tick"]<track.rate*2:
                    continue
                group=track.groups[pid]
                if group is None or "active_weapon_name" not in group:
                    continue
                def norm(x):
                    return "".join(c for c in clean(x).lower() if c.isalnum())
                between=group.loc[left["tick"]:right["tick"],"active_weapon_name"]
                found=between[between.map(norm)==norm(right["weapon"])]
                if len(found):
                    switch=int(found.index[0])
                    if left["tick"]+track.rate<switch<right["tick"]-track.rate:
                        add("switch","换枪 · "+clean(left["weapon"])+" → "+clean(right["weapon"]),
                            switch,pid,.87,.71)
    # Match the throw and the actual blind by owner + grenade entity + tick.
    for flash in flashes:
        t=flash["tick"]
        if not flash["victims"] and not any(0<=track.time(k["tick"])-track.time(t)<4 for k in kills):
            continue
        if flash["throw_tick"] is not None:
            add("pov","投掷闪光弹",flash["throw_tick"],pid,1,.45,priority="A",fps=480)
        subject=max(flash["victims"],key=lambda v:v["seconds"],default=None)
        if subject:
            add("flash_low","闪光弹与敌人同框",t,subject["id"],1.04,.38,point=flash["position"],fps=480)
            add("blinded","敌人受闪反应",t,subject["id"],.06,min(1.25,subject["seconds"]),fps=480)
        else:
            notes.append("没有可靠敌方受闪记录，未安排遮眼特写。")
    for utility in events:
        if actor(utility)!=pid or utility["kind"] not in ("hegrenade_detonate","smokegrenade_detonate","inferno_startburn"):
            continue
        t=utility["tick"]
        if any(abs(track.time(k["tick"])-track.time(t))<=3 for k in kills) or (not kills and (start or at)):
            add("utility","道具作用区域",t,pid,.85,1.12,point=utility.get("position"))
    flight=None
    groups=coverage_groups(kills,track,replay,flight_after)
    if flight_after is not None:
        previous_hit=kills[flight_after-1]["tick"]
        next_hit=kills[flight_after]["tick"]
        takeoff=shift(previous_hit,.64)
        landing=shift(next_fire(parser,pid,takeoff,next_hit),-1.17)
        need(track.time(landing)-track.time(takeoff)>=3.5,
             "两次交火之间的空间不足，预留归位和预瞄后穿梭至少需要 3.5 秒。")
        flight=(takeoff,landing)
    for i,group in enumerate(groups):
        first_hit,last_hit=group[0]["tick"],group[-1]["tick"]
        ticks=[k["tick"] for k in group]
        indices=[j+1 for j,e in enumerate(kills) if e["tick"] in ticks]
        label="、".join(map(str,indices))
        if i==0:
            add("shoulder","越肩交火备选",first_hit,pid,1.85,.75,focus=actor(group[0]),fps=480)
        is_replay=replay is not None and indices[0]==replay[0]
        if len(group)>1 and not is_replay:
            runner=actor(group[-1])
            ta=shift(first_hit,-1.22)
            tb=shift(first_hit,-.18)
            a,b=track.sample(runner,ta),track.sample(runner,tb)
            displacement=round(math.dist(a["xyz"][:2],b["xyz"][:2]),2) if a and b else None
            if displacement is not None and displacement>45:
                add("runner","后一个对手进入枪线",ta,runner,.22,0,through=tb,focus=pid,
                    displacement_xy=displacement,before_hit=ticks[0])
        lead_time=3 if is_replay and i==0 else 1.5
        bounds=None
        if flight and indices[0]==flight_after+1:
            bounds=(min(shift(first_hit,-1.5),landing),shift(last_hit,1.))
        add("pov","第 "+label+" 杀 · 连续第一人称",first_hit,pid,lead_time,1.0,through=last_hit,window=bounds,
            priority="A",fps=480,kill_ticks=ticks,protect_cut=[shift(first_hit,-.13),shift(last_hit,.24)])
        if is_replay:
            people=[actor(e) for e in group]
            replay_end=shift(last_hit,.33)-1 if flight and indices[-1]==flight_after else shift(last_hit,.62)
            shot=add("reverse","高空斜俯回看 · 第 "+label+" 杀",last_hit,pid,0,0,
                     window=(shift(first_hit,-.61),max(last_hit,replay_end)),focus=people[-1],
                     participants=people,coverage="replay",replay_ticks=ticks)
            need(shot and all(any(part["id"]==who and any(p["alive"] and 0<t-p["tick"]<=6
                 for p in part["points"]) for part in shot["tracks"]) for who,t in zip(people,ticks)),
                 "回放缺少命中前的对手轨迹。")
            cam=shot["camera"]
            cam.update(fov_hint=78,height_hint=320,direction="高位斜俯，主角与依次倒下的对手同框，待锁定机位")
            cam["keys"]=camera_keys("reverse",shot["tracks"],pid,people[-1],None,320,
                                    shot["in_tick"],shot["out_tick"])
        if flight and indices[-1]==flight_after:
            if is_replay:
                bridge=add("pov","离身前第一人称衔接",takeoff-1,pid,0,0,window=(replay_end+1,takeoff-1),
                           fps=480,coverage="bridge",flight_after=flight_after)
                need(bridge,"缺少离身前第一人称衔接。")
            rival=actor(kills[flight_after])
            shot=add("rotate","离身追敌再归位",(takeoff+landing)//2,pid,0,0,window=flight,
                     focus=rival,fps=480,coverage="flight",flight_after=flight_after)
            need(shot and len(shot["tracks"])==2 and all(p["points"][0]["tick"]==takeoff and
                 p["points"][-1]["tick"]==landing and p["points"][0]["alive"] and p["points"][-1]["alive"]
                 for p in shot["tracks"]),"穿梭两端缺少主角或对手的存活轨迹。")
            shot["camera"]["direction"]="预留完整离身、会合、跟随、归位区间，待锁定路线"
    for e in objectives:
        t=e["tick"]
        kind=e["kind"]
        if not actor(e) or kind not in ("bomb_planted","bomb_begindefuse","bomb_defused","bomb_exploded"):
            continue
        if actor(e)!=pid and not (clutch and kind=="bomb_planted" and t>=clutch["tick"]):
            continue
        name={"bomb_planted":"完成下包","bomb_begindefuse":"开始拆包",
              "bomb_defused":"拆包成功","bomb_exploded":"炸弹爆炸"}[kind]
        if kind=="bomb_begindefuse" and kills and kills[-1]["tick"]<t:
            last_kill=kills[-1]["tick"]
            if track.time(t)-track.time(last_kill)>1.6:
                add("rotate","转点奔向炸弹",shift(last_kill,.35),pid,.25,.2,through=shift(t,-.25))
        if actor(e)==pid:
            add("pov",name+" · 第一人称保障",t,pid,1.4,.6,priority="A",fps=480)
        add("objective",name,t,actor(e),1.15,1.05)
        if kind=="bomb_defused" and actor(e)==pid:
            add("finish","拆包面部特写收尾",t,pid,2.8,0,priority="B")
    if not any(s["priority"]=="A" for s in shots):
        anchor=hint or (deaths[0]["tick"] if deaths else track.at((track.time(lo)+track.time(hi))/2))
        anchor=max(lo,min(hi,anchor))
        if start:
            add("pov","所选时段 · 第一人称",lo,pid,0,0,through=hi,priority="A",fps=480)
        else:
            add("pov","所选时段 · 第一人称",anchor,pid,10,2 if deaths else 10,priority="A",fps=480)
        notes.append("未检测到选手在范围内的有效击杀或目标动作，请复核所选时段。")
    need(shots and any(s["priority"]=="A" for s in shots),"没有可用的主视角，请检查选手和时间范围。")
    shots.sort(key=lambda x:x["event_tick"])
    for n,s in enumerate(shots,1):
        s["id"]=f"S{n:02}"
    takes=[]
    for s in sorted(shots,key=lambda x:(x["priority"],x["in_tick"])):
        a,b=shift(s["in_tick"],-.6),shift(s["out_tick"],.6)
        if s.get("coverage")=="bridge":
            # A POV bridge is already covered by the preceding kill's primary capture.
            src=next(v for v in takes if v["kind"]=="pov" and
                     v["start_tick"]<=s["in_tick"] and v["end_tick"]>=s["out_tick"])
            src["shots"].append(s["id"])
            s["source"]=src["id"]
            continue
        previous=takes[-1] if takes else None
        if previous and previous["kind"]==s["kind"]=="pov" and track.time(a)-track.time(previous["end_tick"])<=1.5:
            previous["end_tick"]=max(b,previous["end_tick"])
            previous["shots"].append(s["id"])
        else:
            takes.append({"id":f"T{len(takes)+1:02}","priority":s["priority"],"kind":s["kind"],
                          "target":s["target"],"shots":[s["id"]],"fps":s["fps"],"start_tick":a,"end_tick":b})
        s["source"]=takes[-1]["id"]
    for v in takes:
        if replay is not None or flight is not None:
            need(v["end_tick"]-v["start_tick"]+1<=60*track.rate,
                 "单条素材超过 60 秒，请缩短回放或穿梭区间。")
        v["seconds"]=round(track.time(v["end_tick"])-track.time(v["start_tick"]),4)
        v["pre_roll_tick"]=max(first,track.at(track.time(v["start_tick"])-2))
        need(v["seconds"]>0,"时钟异常，录制区间长度为零。")
    if kills and kills[-1]["tick"]==hi==row["end"] and track.rate==64 and not start:
        # round_end can coincide with the killing shot. Verify actual post-round samples.
        tail=parser.parse_ticks(["is_alive"],ticks=[hi+24,hi+48,hi+64])
        live=tail[(tail.steamid.astype(str)==pid)&(tail.is_alive==True)]
        for dt in (64,48,24):
            if hi+dt not in set(live.tick) or any(hi<r["start"]<=hi+dt for r in meta["rounds"]):
                continue
            shot=next(s for s in shots if hi in s.get("kill_ticks",[]))
            src=next(v for v in takes if v["id"]==shot["source"])
            shot["out_tick"]=src["end_tick"]=hi+dt
            shot["post_roll"]=dt
            shot["protect_cut"][1]=hi+15
            src["seconds"]=round(src["seconds"]+dt/64,4)
            notes.append(f"最后击杀与回合结束同时发生，额外保留 {dt} Tick 的命中反馈。")
            break
    for k in kills:
        need(any(v["kind"]=="pov" and v["start_tick"]<=k["tick"]<=v["end_tick"] for v in takes),
             "击杀未被第一人称素材覆盖，停止输出。")
    def totals(group):
        return {"takes":len(group),"seconds":round(sum(t["seconds"] for t in group),2),
                "raw_gib":round(sum(t["seconds"]*t["fps"] for t in group)*1920*1080*1.5/1024**3,2)}
    return {"schema":"cs2-capture-plan/1","status":"offline_plan_only","demo":meta["demo"],
            "sha256":meta["sha256"],"map":meta["map"],"round":number,"round_start":first,"round_end":row["end"],
            "winner":row["winner"],"reason":row["reason"],"tick_rate":track.rate,"player":person,
            "card":clean(card) or person["name"],"team":track.team,"range":[lo,hi],"hint_tick":hint,
            "selection":{"mode":mode,"at":at,"start":start,"end":end},
            "capture":{"size":[1920,1080],"output_fps":120,"shutter":270,"killfeed":"native",
                       "crosshair":"green","audio":"game","tick_bounds":"inclusive"},
            "clutch":clutch,"kills":kills,"flashes":flashes,"objectives":objectives,
            "highlights":{"multikill":str(len(kills))+"K" if len(kills)>=2 else None,
                          "clutch_state":"1v"+str(clutch["opponents"]) if clutch else None,
                          "round_won":row["winner"]=={2:"T",3:"CT"}[track.team]},
            "events":[dict(e,elapsed=round(track.time(e["tick"])-initial,4)) for e in events],
            "shots":shots,"takes":takes,"required":totals([t for t in takes if t["priority"]=="A"]),
            "all":totals(takes),"notes":notes}
