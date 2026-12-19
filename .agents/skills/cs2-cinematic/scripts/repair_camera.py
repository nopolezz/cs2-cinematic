"""03-2. Preview allowed variations of the reviewed move. Pure offline math."""
from copy import deepcopy
import camera_motion as cam
import clearance
import director
import projection
from storyboard import digest

AXES=("height","distance","fov")
OFFSETS={
    "obstruction":[(10,0,0),(0,-15,0),(8,-10,0),(5,0,0),(-6,0,0)],
    "wall":[(0,-20,0),(8,-14,0),(12,0,0),(0,-10,0),(-6,-12,0)],
    "ground":[(8,0,0),(14,0,0),(8,-10,0),(18,0,0)],
    "close":[(0,18,0),(0,0,8),(0,12,6),(8,20,0)],
    "small":[(0,-15,0),(0,0,-6),(0,-10,-4),(0,-22,0)],
    "framing":[(0,0,8),(0,15,0),(7,0,5),(-6,0,0),(0,18,6)],
    "survey":[(8,0,0),(-6,0,0),(0,-15,0),(0,18,0),(0,0,8),(0,0,-6),(8,-10,0)]
}


def permitted(choice):
    spec=choice.get("camera",{})
    if choice["kind"]=="pov" or spec.get("move")=="locked":
        return []
    locks=" ".join(choice.get("locks",[])).lower()
    if any(word in locks for word in ("锁定机位","机位锁定","机位不变","固定机位","不改机位")):
        return []
    words={"height":("高度","height"),"distance":("距离","distance"),"fov":("视场角","焦距","fov")}
    return [k for k in AXES if k in choice["allow"] and k not in spec
            and not any(word in locks for word in words[k])]


def variants(s,choice,baseline,issue):
    spec=choice.get("camera",{})
    permitted_axes=permitted(choice)
    for offsets in OFFSETS[issue]:
        changes={key:offset for key,offset in zip(AXES,offsets) if offset}
        if not changes.keys()<=set(permitted_axes):
            continue
        # Only shift complete endpoint pairs. Keep side, ease, roll, move,
        # aim, match tick, path direction and all explicit endpoints fixed.
        patch={k:[v+delta for v in baseline[k]] for k,delta in changes.items()}
        full=dict(spec,move=baseline["move"],side=baseline["side"])
        full.update({k:deepcopy(patch.get(k,baseline[k])) for k in AXES})
        try:
            cfg=cam.settings(s,full)
        except ValueError:
            continue
        yield changes,full,cfg


def inspect(s,choice,cfg,keys,rows,floor):
    metrics,_=director.grade(s,keys,rows,floor)
    metrics.update(cam.inspect(s,keys,rows,cfg))
    view=projection.preview(s,keys)
    event=next((p for p in view["samples"] if p["tick"]==s["event_tick"]),{})
    target=event.get("target",{})
    bounds=target.get("clipped")
    size=(bounds[3]-bounds[1])/1080 if bounds else None
    state=target.get("state","missing")
    geo=clearance.check_path(s,choice,keys,floor)
    counts=geo["counts"]
    blocked=[]
    notes=[]
    if not geo["complete"]:
        blocked.append("路径采样不完整")
    if any(n and k.split(".")[-1] in ("below","inside_proxy","near_clip") for k,n in counts.items()):
        blocked.append("相机与地面或人体近裁面有冲突风险")
    if metrics["event_edge"]>=1 or state in ("offscreen","behind","near_plane"):
        blocked.append("事件时主体或构图参考点出画")
    elif not bounds:
        notes.append("事件时主体投影证据不足")
    if cfg["move"]=="two_shot" or s["kind"]=="flash_low":
        pt=event.get("event_point")
        if not pt or not (0<=pt[0]<1920 and 0<=pt[1]<1080 and bounds):
            blocked.append("无法验证事件时主体与道具作用点同框")
    if not floor:
        notes.append("缺少导航地面")
    if (metrics["unsupported"] or 0)>.1 or (metrics["gaps"] or 0)>.12:
        notes.append("地面或视线支撑不足")
    if metrics["max_edge"]>=.93 or metrics["off_center"]>.1:
        notes.append("接近画面边缘")
    if metrics["peak_turn"]>150:
        notes.append("存在快速转向")
    if any(n and k.split(".")[-1] in ("grazing","margin","close","unresolved","ambiguous",
                                      "discontinuity","outside_track","track_gap","off_mesh")
           for k,n in counts.items()):
        notes.append("存在近距或几何证据缺口")
    metrics.update(event_state=state,subject_height=round(size,4) if size else None,
                   ticks=view["states"],clearance_counts=dict(counts),samples=geo["checked"])
    return dict(metrics=metrics,blocked=blocked,notes=notes,keys_digest=digest(keys))


def propose(s,choice,floor,sha,recorded,issue):
    if not permitted(choice):
        return dict(issue=issue,status="locked",candidates=[],selected=None)
    baseline=cam.rank(s,choice,floor,sha)["selected"]
    cfg=baseline["params"]
    keys=baseline["keys"]
    rows=director.track(s,s["target"])
    original=inspect(s,choice,cfg,keys,rows,floor)
    original.update(params=cfg,same_recorded=(original["keys_digest"]==recorded if recorded else None))
    seen={original["keys_digest"],recorded}
    options=[]
    for delta,spec,params in variants(s,choice,cfg,issue):
        path=cam.trajectory(s,rows,params)
        key=digest(path)
        if key in seen:
            continue
        seen.add(key)
        data=inspect(s,choice,params,path,rows,floor)
        metrics=data["metrics"]
        before=original["metrics"]
        if issue in ("close","small") and before["subject_height"] and metrics["subject_height"]:
            direction=1 if issue=="small" else -1
            if direction*(metrics["subject_height"]-before["subject_height"])<=0:
                data["blocked"].append("主体占比未向预期方向变化")
        if issue=="framing" and metrics["event_edge"]>=before["event_edge"]:
            data["blocked"].append("关键时刻构图未改善")
        if issue=="ground" and delta.get("height",0)<=0:
            data["blocked"].append("未提高机位")
        score=(metrics["cost"]+metrics["event_edge"]*10+max(0,metrics["max_edge"]-.88)*50+
               max(0,metrics["peak_turn"]-150)*.08+len(data["notes"])*4+
               sum(abs(x) for x in delta.values())*.09)
        data.update(delta=delta,spec=spec,score=round(score,3),keys=path)
        options.append(data)
    options.sort(key=lambda c:(bool(c["blocked"]),c["score"],c["keys_digest"]))
    best=next((x for x in options if not x["blocked"]),None) if floor else None
    return dict(issue=issue,baseline=original,candidates=options,axes=permitted(choice),
                selected=best["keys_digest"] if best else None,status="preview" if best else "blocked")
