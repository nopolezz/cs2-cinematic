"""03-B. Rank applicable recipes and compile a conservative, editable offline storyboard."""
from __future__ import annotations

from copy import deepcopy

import camera_motion
import cutlist
import lessons
import post
import prevention
import problem_library as problems
import storyboard as sb
import technique_events
import technique_library as library
import workflow
from demo_index import need


WEIGHTS = dict(highlight=30, fit=25, music=20, transition=15, variety=10)
BEATS = {"strong","drive","rise","neutral"}


def validate(plan,mode,ctx,d):
    need(mode in workflow.POLICIES,"请选择 A、B 或 C。")
    sb.only(ctx,{"prefer","exclude","recent","beats","landings","pov_only","title_requested",
                 "plan_digest","risks","exceptions"},"手法偏好")
    for k in ("prefer","exclude","recent"):
        values=ctx.get(k,[])
        need(isinstance(values,list) and all(isinstance(x,str) and x in d["recipes"] for x in values),
             k+" 需要已有的组合编号。")
    need(not set(ctx.get("exclude",[])).intersection(ctx.get("prefer",[])),"偏好和禁用冲突。")
    for k in ("pov_only","title_requested"):
        need(type(ctx.get(k,False)) is bool,k+" 应为布尔值。")
    beats,landings=ctx.get("beats",{}),ctx.get("landings",[])
    if beats or landings or "plan_digest" in ctx:
        need(ctx.get("plan_digest")==sb.digest(plan),"音乐或落地标注须与当前计划摘要一致。")
    anchors = {str(s["event_tick"]) for s in plan["shots"]}|{str(k["tick"]) for k in plan["kills"]}
    need(isinstance(beats,dict) and all(t in anchors and b in BEATS for t,b in beats.items()),
         "节奏必须对应本计划的真实事件。")
    need(isinstance(landings,list) and all(type(t) is int and any(
        a["tick"]<t<b["tick"] for a,b in zip(plan["kills"],plan["kills"][1:])) for t in landings),
        "落脚标注应位于两次击杀之间。")


def rank(event,mode,ctx,d,index,recent):
    """Require all facts before scoring. No measured beat means the same prior for everyone."""
    recipes=d["recipes"]
    beats=ctx.get("beats",{})
    anchors=[beats[str(t)] for t in event.get("kills",[event["tick"]]) if str(t) in beats]
    cue="strong" if "strong" in anchors else (anchors[0] if anchors else "neutral")
    out=[]
    for key,r in recipes.items():
        weight=r["modes"]["ABC".index(mode)]
        if (r["slot"]!=event["slot"] or not weight or key in ctx.get("exclude",[])
                or not set(r["when"])<=set(event["tags"]) or r["level"]<2):
            continue
        if ctx.get("pov_only") and ("camera" in r or "manual" in r):
            continue
        if "tail_audio" in r.get("post",{}) and not event.get("at_end"):
            continue
        preferred=key in ctx.get("prefer",[])
        last=recipes[recent[-1]] if recent else None
        link=86
        if last and ("pov" in last["steps"] and r["steps"][0] in ("burst","pov") or
                     last["steps"][-1]==r["steps"][0]):
            link=100
        if last and last.get("camera") and r.get("camera"):
            link=55
        parts=dict(highlight=weight,
                   fit=min(100,(69 if key=="clean" else 85)+4*len(r["when"])+
                           min(3,len(index["cases"].get(key,[])))*2+(r["level"]-3)*5),
                   music=70 if cue=="neutral" else 100 if cue==r["beat"] else 63 if r["beat"]=="neutral" else 49,
                   transition=link,variety=max(10,100-35*recent[-4:].count(key)))
        total=round(sum(parts[k]*v for k,v in WEIGHTS.items())/100,2)
        candidate=dict(id=key,name=r["name"],score=total,parts=parts,level=r["level"],
                       beat=cue,prefer=preferred,matched=r["when"],examples=library.examples(index,key,1))
        if r.get("manual") or r["level"]<3:
            candidate["review"]=r.get("manual","待验证，仅供手动设计参考。")
        out.append(candidate)
    return sorted(out,key=lambda x:(not x["prefer"],-x["score"],x["id"]))


def camera_patch(plan,event,r,d,base,actions,floor,side=None):
    """Never paste old coordinates. Verify a newly computed camera before including it."""
    import production_plan
    shots=plan["shots"]
    sid=event["shots"][0]
    i=base["order"].index(sid)
    shot=shots[i]
    t=shot["event_tick"]
    part=d["parts"][r["camera"]]
    spec=dict(move=part["move"])
    if side:
        spec["side"]=side
    choice=dict(camera=spec,level="flexible",purpose=r["name"],movement=part["do"],
                fallback=part["avoid"])
    if spec["move"]=="match":
        nxt=shots[i+1] if i+1<len(shots) else {}
        pivot=t-24
        need(nxt.get("kill_ticks") and nxt["target"]==shot["target"] and nxt["event_tick"]==t and
             nxt["in_tick"]<=pivot<=nxt["protect_cut"][0],"无同主体直连的安全回切点。")
        spec["match_tick"]=pivot
        choice["direct_next"]=nxt["id"]
    if shot["kind"]=="objective" and any(s["kind"]=="pov" and s["event_tick"]==t and
            base["shots"][s["id"]]["level"]!="optional" for s in shots):
        raise ValueError("同一目标已有主观保障，切换前需手动划分动作归属。")
    a,b=cutlist.desired(shot,lambda s:base["shots"][s["id"]]["level"]!="optional",shots)
    need(b-a>=12,"镜头可用区间过短。")
    for f in actions:
        lo,hi=f["protected"]
        need(b<=lo or a>hi,"会截断连续交火。")
        need(not min(base["order"].index(s) for s in f["shots"]) < i <
             max(base["order"].index(s) for s in f["shots"]),"会在拉枪过程中插镜。")
    need(shot.get("tracks") and any(x.get("points") for x in shot["tracks"]
                                   if x["id"]==shot["target"]),"主体轨迹缺失。")
    options={**base["shots"][sid],**choice}
    result=camera_motion.rank(shot,options,floor,plan["sha256"])
    best=result["selected"]
    geo=production_plan.geometry(shot,options,{"job":{"keys":best["keys"]}},floor)
    issues=list(result["warnings"])+geo["risks"]
    if not geo["complete"] or geo["event"] not in ("inside","partial"):
        issues.append("关键时刻投影或净距信息不足")
    return choice,dict(window=[a,b],warnings=issues,projection=geo["event"],
                       side=best["params"]["side"],event_edge=best["metrics"]["event_edge"])


def visible_action(plan,board):
    edits=post.decisions(plan,board)
    active=[s["edit_choice"] for s in edits if s["edit_choice"]["level"]!="optional"]
    need([t for s in active if s["protection"] for t in s["protection"]["ticks"]]==
         [k["tick"] for k in plan["kills"]],"分镜遗漏或重复了击杀。")
    return [s["id"] for s in active]


def trim_death(plan,patch):
    """Stop the final POV at the player's death while keeping the full hit confirmation."""
    death=next((e["tick"] for e in plan.get("events",[]) if e["kind"]=="player_death" and
                technique_events.identity(e)==plan["player"]["id"] and plan["kills"] and
                e["tick"]>=plan["kills"][-1]["tick"]),None)
    if death is None:
        return None
    board=sb.build(plan,patch)
    edits=post.decisions(plan,board)
    active=[s for s in edits if s["edit_choice"]["level"]!="optional"]
    shot=next(s for s in reversed(active) if s.get("kill_ticks"))
    # Mirror cutlist's source-sharing rule so the trim does not steal a preceding transfer.
    sources={s["id"]:[{"path":s["source"]}] for s in active}
    a,b=cutlist.desired(shot,lambda s:s["id"] in sources,edits,sources)
    a=shot.get("edit_in",a)
    stop=max(shot["protect_cut"][1]+1,death)
    if stop>=b:
        return None
    changes=patch["shots"].setdefault(shot["id"],{})
    changes.setdefault("post",{})["trim"]=[a,stop]
    changes["exit"]="保留最后命中反馈，截去余下的阵亡旁观画面"
    return dict(shot=shot["id"],death=death,trim=[a,stop])


def variations(rows, catalog, index, ctx):
    """Compose alternatives from local facts. Never schedule a camera or copy a route."""
    recipes = catalog["recipes"]
    ideas, used = [], set()
    def options(row):
        for c in row["candidates"]:
            if ("review" not in c and c["id"] not in ctx.get("exclude",[])
                    and not any(k["decision"] in ("lower","review") for k in c.get("checks",[]))):
                yield c
    def evidence(keys):
        return {k:index["cases"][k][0] for k in keys if index["cases"].get(k)}

    previous = None
    for event in (e for e in rows if e["slot"]=="fight"):
        tick = event["tick"]
        primary = list(options(event))
        before = [e for e in rows if (e["slot"]=="lead" and e["into"]==tick)
                  or (e["slot"]=="insert" and e["tick"]<=tick and
                      (previous is None or previous<e["tick"]))
                  or (e["slot"]=="gap" and e["end"]==tick)]
        previous = event["kills"][-1]
        if not primary:
            continue
        pairs = [(e,p,q) for e in before for p in options(e) for q in primary
                 if (p["id"],q["id"]) not in used]
        if not pairs:
            # Even a lone fight can inspire an alternate, with no invented off-screen actor.
            if before or len(ideas)>=3 or primary[0].get("checks"):
                continue
            q=primary[0]
            tags=event["tags"]
            if "trade" in tags:
                extra,line="shared_frame","出枪前让队友与主角同框，沿补枪方向回主视角"
            elif "quick" in tags:
                extra,line="observer","从第一条枪线侧面建立方位，首枪前贴回主视角，连杀和拉枪完整保留"
            elif "sniper" in tags or "long_head" in tags:
                extra,line="entry_path","沿门框露出远点，开枪前让出瞄准线，留住命中后的枪身回落"
            else:
                continue
            if (extra,q["id"]) in used:
                continue
            used.add((extra,q["id"]))
            steps=[extra,*recipes[q["id"]]["steps"]]
            ideas.append(dict(tick=tick,from_tick=None,facts=tags,recipes=[q["id"]],
                              design=line+" → "+q["name"]+"（须核实入场空间）",
                              parts=steps,beat=q["beat"],evidence=evidence([q["id"],*steps]),advice_only=True))
            if len(ideas)==3:
                break
            continue
        def merit(item):
            e,p,q = item
            return (int(p["prefer"])+int(q["prefer"]),e["slot"]!="gap",
                    p["id"] not in ctx.get("recent",[]),p["score"]+q["score"])
        e,p,q = max(pairs,key=merit)
        a,b = p["id"],q["id"]
        used.add((a,b))
        steps = list(dict.fromkeys(recipes[a]["steps"] + recipes[b]["steps"]))
        idea = None
        if "blind" in e["tags"] and not p.get("checks"):
            idea=("flash_track","先顺出手轨迹找到接闪者，闪爆前让出画面中心，再沿转身方向归位")
        elif "long_gap" in e["tags"] and "chase" not in ctx.get("exclude",[]):
            guide=next((c for c in e["candidates"] if c["id"]=="chase" and not c.get("checks")),None)
            if guide:
                idea=("flight","先交代转点，离身看对手绕行，再从同向肩侧归位，停稳后再开枪")
        if idea:
            steps.insert(0,idea[0])
        # A spatial bridge is useful even if the old shots used another map or order.
        line = ("先让观众看清转点去向，借遮挡省去等待，在下次接敌前回到枪线"
                if e["slot"]=="gap" else "沿动作方向交给主视角，留完整瞄准和收枪")
        if idea:
            line=idea[1]+"（需核对路径和实际视线）"
        ideas.append(dict(tick=tick, from_tick=e["tick"], facts=e["tags"], recipes=[a,b],
                          design=(p["name"]+" → " if not idea else "")+line+" → "+q["name"], parts=steps,
                          beat=q["beat"], evidence=evidence([a,b,*steps]), advice_only=True))
        if len(ideas)==3:
            break
    return ideas


def suggest(plan,mode,*,context=None,brief=None,previous=None,index=None,floor=None,review=False,
            history=None,preferences=None):
    ctx={} if context is None else context
    d=library.catalog()
    book=problems.rules(d)
    if index is None:
        index=library.load()
        if preferences is None:
            preferences=lessons.view(lessons.load(),mode,plan["map"])
        if history is None:
            history=problems.load(None,index,book)
    if history is None:
        history=dict(digest=None,cases=[])
    validate(plan,mode,ctx,d)
    base=sb.base(plan)
    events=technique_events.extract(plan,ctx)
    notes=prevention.validate(plan,events,d,book,ctx)
    actions=[e for e in events if e["slot"]=="fight"]
    recent=list(ctx.get("recent",[]))
    if previous is not None:
        sb.check(plan,previous)
    if brief is not None:
        sb.only(brief,{"shots","graphics","order","owners"},"用户分镜")
    user=brief or {}
    # Treat any custom shot/order/ownership as authored, even if only a few fields were set.
    authored=previous is not None or any(k in user for k in ("shots","order","owners"))
    patch={"graphics":{"title":None,"card":None},"shots":{}}
    decisions,options=[],[]
    for e in events:
        if e["slot"]=="fight" and "last" in e["tags"]:
            i=base["order"].index(e["shots"][-1])
            e["at_end"]=all(base["shots"][s]["level"]=="optional" for s in base["order"][i+1:])
        candidates=rank(e,mode,ctx,d,index,recent)
        prevention.assess(plan,e,candidates,book,history,notes,recent)
        lessons.apply(candidates,e,d,preferences,ctx,plan["map"],mode)
        if not candidates and e["slot"] in ("replay","finish","opening"):
            continue
        row=dict(**e,candidates=candidates[:3],applied=None)
        decisions.append(row)
        if authored:
            row["reason"]="保留已有分镜，仅供参考"
            continue
        pick=next((v for v in candidates if "review" not in v),None)
        if not pick:
            row["reason"]="需要专项设计" if candidates else "条件不足或已排除"
            continue
        if pick not in row["candidates"]:
            row["candidates"][-1]=pick
        recipe=d["recipes"][pick["id"]]
        if "camera" in recipe:
            try:
                change,test=camera_patch(plan,e,recipe,d,base,actions,floor,pick.get("try_side"))
            except ValueError as exc:
                row["reason"]=str(exc)
                continue
            row["camera"]=test
            if test["warnings"]:
                row["reason"]="机位待复核"
                row["signal"]=prevention.entry(book,history,plan,pick["id"],"CAM-002","E1","check")
                continue
            options.append((row,pick,change))
        elif e["slot"]=="fight":
            for sid in e["shots"]:
                patch["shots"][sid]=dict(purpose=recipe["name"],post=deepcopy(recipe["post"]),
                                         audio=d["parts"]["native"]["do"])
            row["applied"]=pick["id"]
            recent.append(pick["id"])
        else:
            row["reason"]="交给现有节奏处理，未增加机位"
    # Compare interchangeable lead angles. One per fight. Never reorder the source plan.
    used=set()
    bounds=[]
    for row,pick,change in sorted(options,key=lambda item:(not item[1]["prefer"],-item[1]["score"],item[0]["tick"])):
        sid=row["shots"][0]
        a,b=row["camera"]["window"]
        key=(row["slot"],row.get("into",row["tick"]))
        if ((mode=="A" and used) or key in used or
                any(a<hi and b>lo for lo,hi in bounds) or
                any(v["applied"]=="tail" and base["order"].index(sid)>base["order"].index(v["shots"][-1])
                    for v in decisions)):
            row["reason"]="已有覆盖或会打断结尾"
            continue
        used.add(key)
        bounds.append((a,b))
        patch["shots"][sid]=change
        row["applied"]=pick["id"]
    death_cut=None if authored else trim_death(plan,patch)
    if previous is not None and brief is None:
        board=previous
    else:
        if authored:
            patch=deepcopy(user)
            if previous is None:
                patch["graphics"]={"title":None,"card":None,**patch.get("graphics",{})}
        else:
            patch["graphics"].update(user.get("graphics",{}))
        board=sb.build(plan,patch,previous=previous,stage="review" if review or mode=="A" else "draft",
                       note=workflow.POLICIES[mode]["name"]+" · 事件选镜，离线设计")
    active=visible_action(plan,board)
    alerts=list(prevention.verify_action(plan,board,events))
    for row in decisions:
        row["watch"]=prevention.watch(plan,row,book,history)
        if death_cut and row["slot"]=="fight" and death_cut["shot"] in row["shots"]:
            row["watch"].append(prevention.entry(book,history,plan,row["applied"],"END-001",
                                                 "E2","trim",interval=death_cut["trim"]))
    if ctx.get("pov_only"):
        need(all(s["kind"]=="pov" for s in board["shots"] if s["id"] in active),
             "仅第一人称与已有分镜要求冲突，请明确取舍。")
    report=dict(schema="cs2-technique-match/1",mode=mode,plan_digest=sb.digest(plan),
                      board_digest=board["digest"],library_digest=sb.digest(d),context_digest=sb.digest(ctx),
                      index_digest=index.get("digest"),authored=authored,weights=WEIGHTS,
                      active=active,death_cut=death_cut,events=decisions,
                      prevention=dict(rules=sb.digest(book),history=history.get("digest"),alerts=alerts))
    if mode=="B" and not authored and not ctx.get("pov_only") and not alerts:
        report["variations"]=variations(decisions,d,index,ctx)
    if preferences:
        used={key for row in decisions for c in row["candidates"] for key in c.get("preferences",[])}
        tags={t for row in decisions for t in row["tags"]}
        policies=[p for p in preferences["policies"] if p["id"] in used or
                  (not p["technique"] and (not p["when"] or p["when"] in tags))]
        if policies:
            report["preferences"]=[p["id"] for p in policies]
    return board,report
