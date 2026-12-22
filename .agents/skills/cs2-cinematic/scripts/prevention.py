"""Match historical experience to this plan. A case is advice, never proof of a new fault."""
from __future__ import annotations

import problem_library as problems
from demo_index import need
import storyboard as sb


def scope(plan,event):
    if event["shots"]:
        return event["shots"][-1 if event["slot"] in ("finish","replay") else 0]
    if event["slot"]=="gap":
        return next(s["id"] for s in plan["shots"] if event["tick"] in s.get("kill_ticks",[]))
    return plan["shots"][0]["id"]


def bounds(plan,event):
    if event["slot"]=="gap":
        return event["tick"],event["end"]
    shots=[s for s in plan["shots"] if s["id"] in event["shots"] or s["id"]==scope(plan,event)]
    return min(s["in_tick"] for s in shots),max(s["out_tick"] for s in shots)


def validate(plan,events,d,book,ctx):
    notes=ctx.get("risks",[])
    exceptions=ctx.get("exceptions",[])
    if not notes and not exceptions:
        need(notes==[] and exceptions==[],"风险与创意范围需要列表。")
        return {}
    need(isinstance(notes,list) and isinstance(exceptions,list) and
         ctx.get("plan_digest")==sb.digest(plan),"风险标注未绑定当前计划。")
    # Exact intervals are inclusive. A creative exception changes only this warning.
    allowed=set()
    for x in exceptions:
        sb.only(x,{"shot","first","last","intent"},"创意例外")
        need(x["intent"]=="planned_ground" and type(x["first"]) is int and type(x["last"]) is int,
             "仅支持明确规划的倒地入地段。")
        allowed.add((x["shot"],x["first"],x["last"]))
    need(len(allowed)==len(exceptions),"创意例外重复。")
    out={}
    for x in notes:
        sb.only(x,{"shot","recipe","code","first","last","side","evidence"},"当前镜头风险")
        sid,k,code=x["shot"],x["recipe"],x["code"]
        level=x["evidence"]
        need(code in book and k in book[code]["recipes"] and book[code]["priority"]!="P0"
             and level in ("E1","E2"),"仅允许与手法匹配的当前线索或确认问题。")
        need((x.get("side") in ("left","right") if code=="CAM-001" else "side" not in x),
             "超越路线必须标明受阻侧，其他问题不指定侧向。")
        r=d["recipes"][k]
        matching=[e for e in events if e["slot"]==r["slot"] and scope(plan,e)==sid and
                  set(r["when"])<=set(e["tags"])]
        need(len(matching)==1,"指定手法和本轮动作不符。")
        a,b=bounds(plan,matching[0])
        first,last=x["first"],x["last"]
        need(type(first) is int and type(last) is int and a<=first<=last<=b,
             "风险区间超出指定镜头。")
        item=dict(x)
        token=(sid,first,last)
        if token in allowed and code=="CAM-003" and k=="rollcut":
            need(any(e["kind"]=="player_death" and (e.get("actor") or {}).get("id")==plan["player"]["id"]
                     and matching[0]["tick"]<=e["tick"]<=first for e in plan["events"]),
                 "入地例外不得覆盖人物阵亡之前。")
            item["exception"]=True
            allowed.remove(token)
        group=out.setdefault((sid,k),[])
        need(item not in group,"同一镜头风险重复。")
        group.append(item)
    need(not allowed,"创意例外必须与同镜头入地风险的准确区间配对。")
    return out


def entry(book,history,plan,recipe,code,level,action,**detail):
    rule=book[code]
    row=dict(code=code,priority=rule["priority"],evidence=level,decision=action,
             guidance=rule["action"],**detail)
    ref=problems.related(history,code,recipe,plan["map"])
    if ref:
        row["case"]=ref
    return row


def assess(plan,event,candidates,book,history,notes,recent):
    sid=scope(plan,event)
    for c in candidates:
        k=c["id"]
        checks=[]
        sides=set()
        penalty=False
        seen=set()
        for n in notes.get((sid,k),[]):
            code=n["code"]
            seen.add(code)
            pr=book[code]["priority"]
            decision="check"
            if n.get("exception"):
                decision="planned"
            elif n["evidence"]=="E2":
                if pr=="P1":
                    if code=="CAM-001":
                        sides.add(n["side"])
                        decision="other_side"
                    else:
                        decision="review"
                elif pr=="P2":
                    decision="prefer" if c["prefer"] else "lower"
                    penalty|=not c["prefer"]
                else:
                    decision="preference"
            checks.append(entry(book,history,plan,k,code,n["evidence"],decision,
                                interval=[n["first"],n["last"]],**({"side":n["side"]} if "side" in n else {})))
        if (k in book["EDIT-002"]["recipes"] and "EDIT-002" not in seen and len(recent)>=2 and
                recent[-2:]==[k,k]):
            # Repetition is a stylistic consideration, never a reason to invalidate footage.
            checks.append(entry(book,history,plan,k,"EDIT-002","E2","prefer" if c["prefer"] else "lower"))
            penalty|=not c["prefer"]
        if len(sides)==1:
            c["try_side"]="right" if "left" in sides else "left"
        if len(sides)>1 or any(x["decision"]=="review" for x in checks):
            c["review"]="当前镜头风险已确认，需另选机位或复核。"
        if penalty:
            c["unadjusted"]=c["score"]
            c["score"]=round(c["score"]-8,2)
        if checks:
            c["checks"]=checks
    candidates.sort(key=lambda c:(not c["prefer"],-c["score"],c["id"]))


def watch(plan,event,book,history):
    """Short, contextual preflight hints. Exclude E1 suspicions from learned examples."""
    if not event["candidates"]:
        return []
    recipe=event["applied"] or event["candidates"][0]["id"]
    tags=event["tags"]
    codes=[]
    if event["slot"]=="fight":
        if "quick" in tags:
            codes+=["EDIT-001","SOUND-001"]
        if "last" in tags and plan.get("round_end",10**10)-event["kills"][-1]<=64:
            codes.append("HUD-001")
    else:
        codes={
            "close":["POV-001","CAM-001"],"chase":["CAM-001","MOVE-001","POV-001"],
            "rollcut":["CAM-002","MOVE-002","CAM-003"],"brass_tail":["PACE-002","SOUND-001"],
            "countercut":["SOUND-002","EDIT-003"],"replay":["CAM-002","EDIT-001","SOUND-002"],
            "blind_pair":["EDIT-003"],"stepcut":["MOVE-002","POV-001"],
            "opening":["LOOK-001"],"compress":["PACE-001","SOUND-001"],
            "defuse":["HUD-001","EDIT-003"],"objective":["HUD-001","EDIT-003"],
            "counter":["EDIT-003"],"intercept":["EDIT-003"]}.get(recipe,["CAM-002"])
    return [entry(book,history,plan,recipe,code,None,"reminder") for code in codes
            if recipe in book[code]["recipes"]]


def verify_action(plan,board,events):
    # A locked plan is never rewritten. A third-person cut between protected hits is unsafe.
    active=[s for s in board["shots"] if s["level"]!="optional"]
    protected=[t for s in active if s["protection"] for t in s["protection"]["ticks"]]
    need(protected==[k["tick"] for k in plan["kills"]],"EDIT-001 击杀归属或顺序异常。")
    for f in events:
        if f["slot"]!="fight" or len(f["shots"])<2:
            continue
        indices=[i for i,s in enumerate(active) if s["protection"] and s["protection"]["group"] in f["shots"]]
        need(len(indices)==len(f["shots"]),"EDIT-001 连续命中缺少归属。")
        if indices[-1]-indices[0]+1!=len(indices):
            # Authored inserts require review. The cut may be an intentional alternate take.
            yield dict(code="EDIT-001",shots=f["shots"],decision="check",
                       guidance="连杀中间另有镜头，需核对转移与全部命中。保留原设计。")
