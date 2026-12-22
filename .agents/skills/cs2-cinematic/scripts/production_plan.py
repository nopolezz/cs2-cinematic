"""Compile project clips into exact capture jobs. Never launch a game or run project text."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import re
import subprocess

import batch
import capture
import clearance
import config_guard as guard
import navmesh
import project_files as files
import projection
import repair_camera
import storyboard
from demo_index import need


FOLDER = r"[ST][0-9]{2,4}-CINE[0-9a-f]{12}"
VISUAL = {"wall", "obstruction", "missing_action"}


def alternate_jobs(plan, entry, decision):
    """Only alternate axes within the reviewed move. Never mirror a side or replace a lock."""
    if not entry["job"]["keys"] or decision["locks"]:
        return
    allowed = set(repair_camera.permitted(decision))
    ranked = entry["camera"]
    original = ranked["selected"]["params"]
    seen = {storyboard.digest(entry["job"]["keys"])}
    for other in ranked["backups"]:
        changed = {k for k, v in other["params"].items() if original.get(k) != v}
        if not changed or not changed <= allowed:
            continue
        metrics = other["metrics"]
        if (metrics["event_edge"] >= 1 or (metrics.get("unsupported") or 0) > .1
                or (metrics.get("gaps") or 0) > .12):
            continue
        alt = deepcopy(entry)
        alt["override"]["keys"] = other["keys"]
        alt["job"] = capture.job(plan, entry["id"], alt["override"])
        signature = storyboard.digest(alt["job"]["keys"])
        if signature not in seen:
            seen.add(signature)
            alt["camera"]["selected"] = deepcopy(other)
            alt["camera"]["backups"] = []
            yield alt


def geometry(shot, choice, entry, floor):
    keys = entry["job"]["keys"]
    view = projection.preview(shot, keys)
    proximity = clearance.check_path(shot, choice, keys, floor)
    at = next(s["target"]["state"] for s in view["samples"] if s["tick"] == shot["event_tick"])
    danger = [k for k, n in proximity["counts"].items()
              if n and k.endswith((".inside_proxy", ".near_clip", ".below", ".grazing"))]
    return dict(event=at, projected=view["states"], complete=proximity["complete"], risks=danger)


def compile_jobs(state, cs2, only=None):
    """Names are scoped by clip. A single authorized S must never expand to its parent T."""
    need(state["clips"], "请先绑定高光计划。")
    requested = set(only or ())
    need(only is None or (only and len(requested) == len(only)), "限定范围为空或重复。")
    jobs, floors = {}, {}
    for key, clip in state["clips"].items():
        ids = [s.split("/", 1)[1] for s in only or () if s.startswith(key+"/")]
        if only and not ids:
            continue
        ref = files.source(state, clip["demo"])
        plan = storyboard.read(files.verify(clip["plan"], True))
        need(plan["sha256"] == ref["sha256"] and plan["round"] == clip["round"]
             and plan["player"]["id"] == clip["player_id"], "计划与工程身份不一致。")
        board = (storyboard.read(files.verify(clip["board"], True)) if clip["board"] else
                 storyboard.build(plan, {"graphics":{"title":None, "card":None}},
                                  stage="review", note="自动速剪默认镜头"))
        storyboard.check(plan, board)
        active = {s["id"]: s for s in board["shots"] if s["level"] != "optional"}
        need(list(active) == clip["order"], "工程顺序和分镜不同，请先核实。")
        kills = [t for s in active.values() if s["protection"] for t in s["protection"]["ticks"]]
        need(kills == [k["tick"] for k in clip["kills"]], "必保击杀不完整或重复。")
        # Keep primary POV coverage even when the cut uses a reverse angle.
        coverage = dict(active)
        for s in board["shots"]:
            if any(a["protection"] and a["protection"]["group"] == s["id"] for a in active.values()):
                coverage[s["id"]] = s
        by_take = list(dict.fromkeys(s["source"] for s in coverage.values()))
        need(all(x in coverage or x in by_take for x in ids), "指定镜头不在本版采集范围。")
        if plan["map"] not in floors:
            floors[plan["map"]] = navmesh.load(cs2, plan["map"])
        floor, nav = floors[plan["map"]]
        for entry in batch.prepare(plan, ids or by_take, floor, board=board):
            label = key+"/"+entry["id"]
            shots = [s for s in entry["shots"] if s in coverage]
            need(shots, "素材没有对应在用镜头。")
            first = coverage[shots[0]]
            choices = [entry, *alternate_jobs(plan, entry, first)]
            # Existing continuous POV may cover one S. This is a read-only option,
            # never a fallback capture request for the longer T interval.
            parent = None
            if entry["id"].startswith("S") and first["kind"] == "pov":
                parent = dict(id=first["source"], job=capture.job(plan, first["source"]))
                need(parent["job"]["begin"] <= entry["job"]["begin"] < entry["job"]["end"]
                     <= parent["job"]["end"], "主视角素材未完整覆盖指定镜头。")
            checks = []
            if entry["job"]["keys"]:
                shot = next(s for s in plan["shots"] if s["id"] == shots[0])
                for option in choices:
                    checks.append(geometry(shot, first, option, floor))
                good = [i for i,c in enumerate(checks) if not i or (
                    c["complete"] and not c["risks"] and c["event"] in ("inside", "partial"))]
                choices = [choices[i] for i in good]
                checks = [checks[i] for i in good]
            info = dict(clip=key, demo_sha256=plan["sha256"], selection=entry["id"], shots=shots, map=plan["map"],
                        action=first["action"], move=first["movement"], title=entry["title"],
                        round=plan["round"], kind=first["kind"], player=clip["player"],
                        fps=entry["job"]["fps"], start=entry["job"]["begin"], end=entry["job"]["end"],
                        required=any(coverage[s]["level"] == "required" for s in shots),
                        kills=[t for s in shots if coverage[s]["protection"] for t in coverage[s]["protection"]["ticks"]],
                        warnings=entry.get("camera", {}).get("warnings", []), geometry=checks,
                        alternatives=len(choices)-1,
                        binding=storyboard.digest([clip["plan"]["sha256"], board["digest"], nav,
                                                   [c["job"] for c in choices]]))
            jobs[label] = dict(info=info, choices=choices, parent=parent, plan=plan, board=board, nav=nav,
                               plan_path=Path(clip["plan"]["path"]), demo=Path(ref["path"]))
    need(jobs and (not only or requested == set(jobs)), "存在不属于本工程的片段或镜号。")
    return jobs


def catalog(local, jobs):
    """Read only local capture records, never open paths supplied inside them."""
    index = defaultdict(list)
    names = {j["info"]["selection"] for j in jobs.values()}
    names.update(spec["parent"]["id"] for spec in jobs.values() if spec["parent"])
    for folder in sorted(guard.plain(local, "takes").iterdir()):
        if not re.fullmatch(FOLDER, folder.name) or folder.name.split("-")[0] not in names:
            continue
        try:
            data = storyboard.read(guard.plain(folder, "capture.json"))
            key = (data["sha256"], data["selection"], storyboard.digest(data["job"]))
            index[key].append(folder)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return index


def matches(index, spec, variant):
    for entry in (spec["choices"][variant], spec["parent"]):
        if entry:
            yield from index[(spec["plan"]["sha256"], entry["id"], storyboard.digest(entry["job"]))]


def source_entry(spec, variant, name):
    parent = spec["parent"]
    if parent and name.startswith(parent["id"]+"-"):
        return parent
    return spec["choices"][variant]


def quality(media, folder, info, result):
    """Scan original video and WAV, not just the preview. Warnings never request a take."""
    import source_metrics
    import source_qc
    metrics = source_metrics.scan(media, guard.plain(folder, "raw", "take0000"))
    need(metrics["fps"] == info["fps"] and metrics["total"] == result["frames"]
         and 0 < result["usable"] <= metrics["total"], "原片规格和录制报告不一致。")
    need(abs(metrics["total"]/metrics["fps"] - (info["end"]-info["start"])/64) <= .1,
         "原片时长与任务不符。")
    qc = source_qc.evaluate(metrics, 0, result["usable"], info["kind"])
    codes = sorted({x["code"] for x in qc["issues"] if x["severity"] != "context"})
    fatal = [x["code"] for x in qc["issues"] if x["severity"] == "error"]
    need(not fatal, "原片检查未通过 "+", ".join(fatal))
    return dict(status=qc["status"], flags=codes, scan_version=2,
                overlay_review=sorted(set(codes)&{"panel","hud"}),
                overlay_scope="central-panel-and-text-only",
                windows=[{k:x[k] for k in ("code","start","end")}
                         for x in qc["issues"] if x["severity"] == "review"][:12])


def candidate(folder, spec, variant, media, cached=None):
    entry = source_entry(spec, variant, folder.name)
    need(re.fullmatch(FOLDER, folder.name) and folder.name.startswith(entry["id"]+"-"),
         "采集目录标识不一致。")
    result = batch.verify_result(folder, entry, spec["plan"]["sha256"])
    digest = storyboard.digest(result)
    if cached and cached["qc"].get("scan_version")==2 and cached["digest"] == digest and cached["variant"] == variant:
        return deepcopy(cached)
    qc = quality(media, folder, dict(spec["info"], start=entry["job"]["begin"], end=entry["job"]["end"]), result)
    qc["scan_version"]=2
    log = storyboard.read(guard.plain(folder, "capture.json"))
    start = next((int(e.split()[1]) for e in log.get("events", []) if e.startswith("START ")),
                 entry["job"]["begin"])
    for window in qc["windows"]:
        tick = round(start + window["start"]*64 / entry["job"]["fps"])
        window["approx_tick"] = tick
        window["nearby"] = sorted({e["kind"] for e in spec["plan"].get("events", [])
                                   if abs(e["tick"]-tick) <= 12 and e["kind"] in
                                   ("flashbang_detonate","player_blind","hegrenade_detonate","player_death")})
    return dict(folder=folder.name, selection=entry["id"], digest=digest, qc=qc, variant=variant)


def discover(local, jobs, media, history, previous):
    index = catalog(local, jobs)
    rejected = {e["folder"] for e in history if e["action"] == "reject"}
    tasks = {}
    for label, spec in jobs.items():
        info = spec["info"]
        old = previous.get("tasks", {}).get(label)
        cached = {}
        if old and old["binding"] == info["binding"]:
            cached = {c["folder"]:c for c in old["candidates"]}
        last = max((e["variant"] for e in history if e["action"] == "reject"
                    and e["task"] == label and e["binding"] == info["binding"]), default=-1)
        candidates, invalid = [], []
        variant = 0
        for variant in range(len(spec["choices"])):
            for folder in matches(index, spec, variant):
                if folder.name in rejected:
                    continue
                try:
                    candidates.append(candidate(folder, spec, variant, media, cached.get(folder.name)))
                except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                    invalid.append(dict(folder=folder.name, reason=str(exc)[:200]))
            if candidates or variant > last:
                break
        status = "retake" if variant else "queued"
        if candidates:
            status = "review"
        elif invalid:
            status = "check"
        elif variant <= last:
            status = "blocked"
        tasks[label] = dict(**info, state=status, candidates=candidates, invalid=invalid,
                            attempts=[], selected=None, variant=variant)
        if old and old["state"] == "selected" and any(c["folder"] == old["selected"] and
                c == cached.get(c["folder"]) for c in candidates):
            tasks[label].update(state="selected", selected=old["selected"], post_review=old["post_review"])
        if status == "blocked":
            tasks[label]["error"] = "无符合约束的备用机位，请复核设计。"
    return tasks


def estimate(jobs, labels):
    return sum(batch.size([jobs[key]["choices"][0]], jobs[key]["demo"].stat().st_size) for key in labels)
