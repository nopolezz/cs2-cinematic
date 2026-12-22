"""Detect actions in an offline capture plan. Elapsed time is preferred over raw tick gaps."""
from __future__ import annotations

import math

import storyboard
from demo_index import need


def point(x):
    return (isinstance(x, (list, tuple)) and len(x)==3 and
            all(type(v) in (float,int) and math.isfinite(v) for v in x))


def identity(e,role="actor"):
    return (e.get(role) or {}).get("id")


def traits(plan,hits,deaths,seconds):
    pid,side = plan["player"]["id"],plan.get("team")
    tags = {"kill", "quick" if len(hits)>1 else "single"}
    if all(h.get("headshot") for h in hits):
        tags.add("all_heads")
    weapons = {h.get("weapon") for h in hits}
    if len(weapons)==1 and all(weapons):
        if len(hits)>1:
            tags.add("same_weapon")
        if weapons <= {"awp","ssg08","scar20","g3sg1"}:
            tags.add("sniper")
    for hit in hits:
        at,victim = hit.get("attacker") or {},hit.get("actor") or {}
        need(at.get("id",pid)==pid and victim.get("id")!=pid,"击杀归属与主角不符。")
        if hit.get("headshot"):
            tags.add("head")
            if (point(at.get("position")) and point(victim.get("position")) and
                    math.dist(at["position"],victim["position"])>=1200):
                tags.add("long_head")
        tags.update(k for k in ("thrusmoke","penetrated","noscope","attackerblind") if hit.get(k))
        if side in (2,3) and victim.get("id") and victim.get("team")==5-side and any(
                identity(e) not in (pid,None) and e["actor"].get("team")==side and
                identity(e,"attacker")==victim["id"] and e["tick"]<hit["tick"] and
                0<seconds(e["tick"],hit["tick"])<=3 for e in deaths):
            tags.add("trade")
    return tags


def fights(plan,seconds):
    """Join nearby POV shots even when the planner assigned several shot IDs."""
    pid = plan["player"]["id"]
    deaths = [e for e in plan.get("events",[]) if e["kind"]=="player_death"]
    hits = {k["tick"]:k for k in plan["kills"]}
    groups = []
    for shot in plan["shots"]:
        times = shot.get("kill_ticks")
        if not times:
            continue
        need(shot["target"]==pid,"第一人称击杀镜头与主角不一致。")
        if not groups or seconds(groups[-1][-1]["kill_ticks"][-1],times[0])>1.5:
            groups.append([])
        groups[-1].append(shot)
    for i,group in enumerate(groups):
        ticks = [t for s in group for t in s["kill_ticks"]]
        start,end = ticks[0],ticks[-1]
        tags = traits(plan,[hits[t] for t in ticks],deaths,seconds)
        if i==len(groups)-1:
            tags.add("last")
            death = next((e for e in deaths if identity(e)==pid and e["tick"]>=end),None)
            if death and seconds(end,death["tick"])<=3:
                tags.add("death")
            if hits[end].get("headshot") and group[-1]["out_tick"]-end>=23 and (
                    not death or seconds(end,death["tick"])>=.7):
                tags.add("release")
        if plan.get("clutch") and plan["clutch"]["tick"]<=start:
            tags.add("clutch")
        yield dict(slot="fight",tick=start,shots=[s["id"] for s in group],kills=ticks,
                   protected=[group[0]["protect_cut"][0],group[-1]["protect_cut"][1]],
                   intervals=[round(seconds(a,b),4) for a,b in zip(ticks,ticks[1:])],
                   tags=sorted(tags))


def insert_tags(plan,s):
    kind,t,target = s["kind"],s["event_tick"],s["target"]
    tags = {kind}
    events = [e for e in plan.get("events",[]) if e["tick"]==t and identity(e)==target]
    if kind=="flash_low" and point(s.get("point")) and any(
            f["tick"]==t and f.get("position")==s["point"] and
            any(v["id"]==target and v["seconds"]>0 for v in f["victims"])
            for f in plan.get("flashes",[])):
        tags.add("blind")
    if kind=="utility" and point(s.get("point")) and any(
            e.get("position")==s["point"] and e["kind"] in (
                "smokegrenade_detonate","inferno_startburn","hegrenade_detonate") for e in events):
        tags.add("point")
    if kind=="objective":
        for e in plan.get("objectives",[]):
            if e["tick"]==t and identity(e)==target and e["kind"] in (
                    "bomb_planted","bomb_defused","bomb_begindefuse","bomb_exploded"):
                tags.add("bomb")
                if e["kind"]=="bomb_defused":
                    tags.add("defuse")
                if plan.get("clutch") and t>=plan["clutch"]["tick"]:
                    tags.add("clutch")
    if kind=="ally_fall" and plan.get("clutch") and t<=plan["clutch"]["tick"]+2 and any(
            e["kind"]=="player_death" and target!=plan["player"]["id"] and
            plan.get("team") in (2,3) and e["actor"].get("team")==plan["team"] for e in events):
        tags.add("clutch")
    if kind=="reverse" and s.get("coverage")!="replay" and any(
            identity(k)==target and k["tick"]>s["out_tick"] for k in plan["kills"]):
        tags.add("arrival")
    return sorted(tags)


def extract(plan,context):
    storyboard.base(plan)
    clock = {e["tick"]:e["elapsed"] for e in plan.get("events",[]) if "elapsed" in e}
    def seconds(a,b):
        diff = clock[b]-clock[a] if a in clock and b in clock else (b-a)/plan["tick_rate"]
        need(math.isfinite(diff) and diff>=0,"事件时间倒退或异常。")
        return diff

    action = list(fights(plan,seconds))
    result = []
    if context.get("title_requested"):
        result.append(dict(slot="opening",tags=["title_requested"],shots=[],tick=plan["shots"][0]["in_tick"]))
    for i,f in enumerate(action):
        if i:
            a,b = action[i-1]["kills"][-1],f["kills"][0]
            gap = seconds(a,b)
            tags = ["gap"]
            if 5.5<=gap<=20:
                tags.append("long_gap")
            if any(a<t<b for t in context.get("landings",[])):
                tags.append("landing")
            result.append(dict(slot="gap",tick=a,end=b,seconds=round(gap,4),tags=tags,shots=[]))
        result.append(f)
        result.append(dict(slot="replay",tick=f["kills"][-1],tags=f["tags"],shots=f["shots"]))
        if "last" in f["tags"]:
            result.append(dict(slot="finish",tick=f["kills"][-1],tags=f["tags"],shots=f["shots"]))
    for s in plan["shots"]:
        kind,t = s["kind"],s["event_tick"]
        if kind in ("shoulder","runner","approach") and action:
            target = s.get("before_hit",t) if kind!="approach" else action[0]["tick"]
            if target not in {f["tick"] for f in action} or (kind=="approach" and t>=target):
                continue
            result.append(dict(slot="lead",tick=t,into=target,shots=[s["id"]],tags=[kind]))
        elif kind in ("ally_fall","objective","switch","flash_low","utility","reverse"):
            result.append(dict(slot="insert",tick=t,shots=[s["id"]],tags=insert_tags(plan,s)))
    # A shoulder's event_tick is the future hit. Order it before the POV that it introduces.
    return sorted(result,key=lambda e:(e["tick"],e["slot"]!="lead"))
