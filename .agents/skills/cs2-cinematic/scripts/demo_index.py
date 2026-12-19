"""Offline CS2 match index and round clock. Treat demo text as data only."""
from __future__ import annotations
from collections import Counter, defaultdict
import bisect
import hashlib
import math
import re
from statistics import median

RULES="CCSGameRulesProxy.CCSGameRules."
WARM=RULES+"m_bWarmupPeriod"
LENGTH=RULES+"m_iRoundTime"
START=RULES+"m_fRoundStartTime"
EVENTS=("round_start","round_freeze_end","round_end","player_death","bomb_beginplant",
        "bomb_planted","bomb_begindefuse","bomb_abortdefuse","bomb_defused","bomb_exploded",
        "weapon_fire","flashbang_detonate","player_blind","smokegrenade_detonate",
        "hegrenade_detonate","inferno_startburn","decoy_started")
UTIL={"flashbang","hegrenade","smokegrenade","decoy","molotov","incgrenade"}

def need(test,why):
    if not test:
        raise ValueError(why)

def clean(v):
    if v is None or str(v) in ("nan","<NA>","None"):
        return ""
    return " ".join(str(v).split())[:128]

def num(v):
    try:
        x=float(v)
        return x if math.isfinite(x) else None
    except (TypeError,ValueError):
        return None

def integer(v):
    x=num(v)
    return int(x) if x is not None else None

def xyz(row,pre="",lower=False):
    q=[num(row.get(pre+k)) for k in ("xyz" if lower else "XYZ")]
    return [round(v,2) for v in q] if None not in q else None

def steam(v):
    s=clean(v)
    return s if re.fullmatch(r"[1-9]\d{0,19}",s) else None

def fingerprint(path):
    need(path.is_file() and path.suffix.lower()==".dem","请选择已解压的 .dem 文件。")
    with path.open("rb") as f:
        need(f.read(8)==b"PBDEMS2\x00","不是标准 CS2 Demo，需先解压并检查文件。")
        f.seek(0)
        h=hashlib.sha256()
        while data:=f.read(1024*1024):
            h.update(data)
    return h.hexdigest()

def event(kind,row):
    item={"kind":kind,"tick":int(row["tick"])}
    for src,dst in (("user","actor"),("attacker","attacker"),("assister","assist")):
        name=clean(row.get(src+"_name"))
        pid=steam(row.get(src+"_steamid"))
        if pid or name:
            item[dst]={"id":pid,"name":name,"team":integer(row.get(src+"_team_num"))}
            pos=xyz(row,src+"_")
            if pos:
                item[dst]["position"]=pos
    if kind=="weapon_fire":
        weapon=clean(row.get("weapon")).removeprefix("weapon_")
        if weapon not in UTIL:
            return None
        item.update(kind="utility_throw",weapon=weapon)
    if kind=="player_death":
        item["weapon"]=clean(row.get("weapon"))
        for k in ("headshot","noscope","thrusmoke","attackerblind","penetrated"):
            item[k]=bool(num(row.get(k)))
    for k in ("entityid","site","haskit"):
        if integer(row.get(k)) is not None:
            item[k]=integer(row[k])
    if kind=="player_blind":
        item["seconds"]=round(num(row.get("blind_duration")) or 0,3)
    if xyz(row,lower=True):
        item["position"]=xyz(row,lower=True)
    return item

def opponent(a,b):
    return bool(a.get("id") and b.get("id") and a["id"]!=b["id"] and
                {a.get("team"),b.get("team")}=={2,3})

def enemy_kill(e):
    return e["kind"]=="player_death" and opponent(e.get("attacker",{}),e.get("actor",{}))

def make_rounds(starts,ends,markers):
    starts=sorted(starts,key=lambda r:r["tick"])
    ends=sorted(ends,key=lambda r:r["tick"])
    result=[]
    notes=[]
    for i,row in enumerate(starts):
        t=int(row["tick"])
        next_t=int(starts[i+1]["tick"]) if i+1<len(starts) else math.inf
        n=integer(row.get("total_rounds_played"))
        if n is None or n<0 or num(row.get(WARM))!=0:
            continue
        number=n+1
        hits=[z for z in ends if t<int(z["tick"])<next_t and integer(z.get("total_rounds_played"))==number]
        if len(hits)!=1:
            notes.append(f"第 {number} 回合边界不完整或重赛，跳过冻结结束 Tick {t}。")
            continue
        end=hits[0]
        hi=int(end["tick"])
        events=[e for e in markers if t<=e["tick"]<=hi]
        kills=Counter(e["attacker"]["id"] for e in events if enemy_kill(e))
        result.append({"round":number,"start":t,"end":hi,"seconds":integer(row.get(LENGTH)),
                       "reason":clean(end.get("reason")),"winner":clean(end.get("winner")),
                       "plant":next((e["tick"] for e in events if e["kind"]=="bomb_planted"),None),
                       "kills":dict(kills),"events":events})
    need(result,"没有可确认起止边界的正式回合。请检查 Demo 完整性。")
    repeats=Counter(r["round"] for r in result)
    for row in result:
        if repeats[row["round"]]>1:
            notes.append(f"第 {row['round']} 回合出现多次，需指定冻结结束 Tick。")
    return result,list(dict.fromkeys(notes))

def inspect_demo(path):
    digest=fingerprint(path)
    from demoparser2 import DemoParser
    p=DemoParser(str(path))
    roster=defaultdict(list)
    def register(pid,name):
        if pid and name and name not in roster[pid]:
            roster[pid].append(name)
    for row in p.parse_player_info().to_dict("records"):
        register(steam(row.get("steamid")),clean(row.get("name")))
    tables=dict(p.parse_events(list(EVENTS),player=["team_num","X","Y","Z"],
                               other=["total_rounds_played",WARM,LENGTH]))
    need("round_freeze_end" in tables and "round_end" in tables,"缺少回合事件，无法安全生成计划。")
    markers=[]
    # Parser table order can vary between processes. Keep simultaneous events
    # stable for plan digests without reordering rows within a single event type.
    for name in EVENTS:
        if name not in tables or name.startswith("round_"):
            continue
        df=tables[name]
        if name=="weapon_fire":
            df=df[df.weapon.isin(UTIL|{"weapon_"+w for w in UTIL})]
        for row in df.to_dict("records"):
            e=event(name,row)
            if not e:
                continue
            for key in ("actor","attacker","assist"):
                if key in e:
                    register(e[key]["id"],e[key]["name"])
            markers.append(e)
    markers.sort(key=lambda e:e["tick"])
    rounds,notes=make_rounds(tables["round_freeze_end"].to_dict("records"),
                             tables["round_end"].to_dict("records"),markers)
    if any(e["kind"]=="player_death" and not e.get("actor",{}).get("id") for e in markers):
        notes.append("存在无身份标识的阵亡，机器人或未知目标不计入可靠击杀统计。")
    return p,{"schema":"cs2-index/1","demo":path.name,"sha256":digest,
              "map":clean(p.parse_header().get("map_name")) or "unknown",
              "roster":[{"id":key,"name":names[0],"aliases":names} for key,names in roster.items()],
              "rounds":rounds,"notes":notes}

def select_round(meta,number,freeze=None):
    hits=[r for r in meta["rounds"] if r["round"]==number and (freeze is None or r["start"]==freeze)]
    need(len(hits)==1,"该回合缺失或有重赛，请核对索引或指定 --freeze-tick。")
    return hits[0]

def select_player(meta,query):
    q=clean(query).casefold()
    exact=[p for p in meta["roster"] if q==p["id"]]
    hits=exact or [p for p in meta["roster"] if q and q in [a.casefold() for a in p["aliases"]]]
    if not hits and len(q)>=2:
        # Some tournament demos prepend a title to the actual nickname.
        hits=[p for p in meta["roster"] if any(a.casefold().endswith(" "+q) for a in p["aliases"])]
    need(len(hits)==1,"未找到唯一选手。请核对昵称，重名时使用 SteamID64。")
    return hits[0]

def seconds(text):
    need(re.fullmatch(r"\d{1,3}:[0-5]\d(?:\.\d{1,3})?",text),"时间请写成 分:秒，例如 01:26。")
    a,b=text.split(":")
    return int(a)*60+float(b)

class RoundTrack:
    """Use actual per-tick game time and team/alive state, never a fixed server rate."""
    def __init__(self,parser,row,who):
        lo,hi=row["start"],row["end"]
        need(0<hi-lo<=100000,"回合跨度异常，停止建立轨迹。")
        frame=parser.parse_ticks(["game_time",START,LENGTH,"team_num","is_alive","X","Y","Z","yaw","pitch","duck_amount","active_weapon_name"],
                                 ticks=list(range(lo,hi+1)))
        frame=frame[(frame.tick>=lo)&(frame.tick<=hi)].sort_values("tick")
        frame=frame.assign(pid=frame.steamid.astype(str))
        frame=frame[frame.team_num.isin([2,3])]
        self.frame=frame
        self.row=row
        self.who=who
        own=frame[frame.pid==who]
        need(not own.empty,"目标选手未参加这个回合。")
        need(own.team_num.nunique()==1,"回合内选手阵营变化，请人工确认。")
        self.team=int(own.team_num.iloc[0])
        self.groups={str(k):d.drop_duplicates("tick").set_index("tick") for k,d in frame.groupby("pid")}
        self.clock=frame.drop_duplicates("tick").set_index("tick")
        self.ticks=[int(x) for x in self.clock.index]
        self.times=[float(x) for x in self.clock.game_time]
        need(len(self.ticks)>1 and self.ticks[0]==lo and hi-self.ticks[-1]<=2,"回合边缘时钟样本不足。")
        steps=[(b-a)/(s-t) for a,b,s,t in zip(self.ticks,self.ticks[1:],self.times[1:],self.times)
               if s>t and b>a]
        need(steps and all(math.isfinite(x) for x in self.times) and
             all(a<=b for a,b in zip(self.times,self.times[1:])),"游戏时钟缺失或倒退，请人工复核。")
        self.rate=round(median(steps),4)
        need(1<=self.rate<=1024,"时钟采样异常。")

    def time(self,tick):
        i=bisect.bisect_left(self.ticks,tick)
        need(i<len(self.ticks) and self.ticks[i]==tick,"关键事件缺少游戏时钟样本。")
        return self.times[i]

    def at(self,t):
        i=min(len(self.times)-1,bisect.bisect_left(self.times,t))
        if i and abs(self.times[i-1]-t)<abs(self.times[i]-t):
            i-=1
        return self.ticks[i]

    def locate(self,text,mode):
        goal=seconds(text)
        plant=self.row["plant"]
        if mode=="plant":
            need(plant is not None,"此回合没有已完成的下包。")
            base=self.time(plant)
        axis=[]
        for i,t in enumerate(self.ticks):
            if mode=="left" and plant is not None and t>=plant:
                continue
            if mode=="plant" and t<plant:
                continue
            if mode=="plant":
                value=self.times[i]-base
            elif mode=="demo":
                value=t/self.rate
            else:
                value=self.times[i]-float(self.clock[START].iloc[i])
                if mode=="left":
                    value=float(self.clock[LENGTH].iloc[i])-value
            if abs(value-goal)<=max(.05,1.1/self.rate):
                axis.append((abs(value-goal),t))
        need(axis,"时间不在当前回合有效范围。下包后请使用 plant，整场时间请用 demo。")
        need(axis[-1][1]-axis[0][1]<=max(4,self.rate*.25),"时间点存在重复或暂停，请核对。")
        return min(axis)[1]

    def clutch(self):
        own=self.groups[self.who]
        alive=self.frame[self.frame.is_alive==True]
        counts=alive.groupby(["tick","team_num"]).size().unstack(fill_value=0)
        if self.team not in counts or 5-self.team not in counts:
            return None
        ticks=counts.index[(counts[self.team]==1)&(counts[5-self.team]>0)]
        candidates=own.index[own.is_alive==True].intersection(ticks)
        if candidates.empty:
            return None
        t=int(candidates.min())
        # A disappearance alone is not evidence of a clutch.
        if t!=self.row["start"] and not any(e["kind"]=="player_death" and
                e.get("actor",{}).get("team")==self.team and abs(e["tick"]-t)<=2
                for e in self.row["events"]):
            return None
        return {"tick":t,"opponents":int(counts.loc[t,5-self.team])}

    def sample(self,pid,t):
        g=self.groups.get(pid)
        if g is None or t not in g.index:
            return None
        data=g.loc[t]
        pos=xyz(data)
        if not pos:
            return None
        return {"tick":int(t),"xyz":pos,"yaw":num(data.yaw),"pitch":num(data.pitch),"alive":bool(data.is_alive),
                "duck":num(data.get("duck_amount")) or 0}
