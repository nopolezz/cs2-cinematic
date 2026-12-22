"""Project capture coordinator. Only 'run --record' can enter the live adapter."""
from __future__ import annotations

import argparse
from collections import Counter
import configparser
from copy import deepcopy
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch
import config_guard as guard
import probes
import production_plan as plan
import project
import setup_env as setup
import storyboard
from demo_index import need


def checkpoint(path, state, action, **detail):
    q = state["queue"]
    counts = dict(Counter(t["state"] for t in q["tasks"].values()))
    if any(x in counts for x in ("stopped", "blocked", "check")):
        msg = "核对异常及配置，不自动重试"
    elif "running" in counts:
        msg = "采集中，如中断先检查配置和现场"
    elif q["paused"]:
        msg = "已在素材之间暂停，核对本次剩余范围"
    elif "retake" in counts or "queued" in counts:
        msg = "核对本次采集范围和剩余补拍额度"
    elif "review" in counts:
        msg = "复核原片和关键动作，固定本版选片"
    else:
        msg = "指定素材已选定，继续核对时间线和运动质量"
    q.update(counts=counts, next=msg, revision=state["revision"]+1)
    project.save(path, state, action, queue_id=q["id"], **detail)


def current(state):
    q = state.get("queue")
    need(q and q["schema"] == "cs2-production/1" and q["revision"] == state["revision"],
         "清单尚未生成或工程已有修改，请重新离线准备。")
    return q


def review_holds(tasks):
    """A suspect picture blocks only further takes of that Demo until inspected."""
    held={}
    for label,t in tasks.items():
        if t["state"]!="review" or not t.get("demo_sha256"):
            continue
        for c in t["candidates"]:
            qc=c["qc"]
            reasons=set(qc["flags"])&{"freeze","edge_echo","hud","panel"}
            jumps=[x for x in qc["windows"] if x["code"]=="jump" and not x.get("nearby")]
            if len(jumps)>=3:
                reasons.add("repeated_jump")
            if reasons:
                held.setdefault(t["demo_sha256"],{})[label]=sorted(reasons)
    return held


def summary(state, detail=False):
    q = current(state)
    tasks = q["tasks"]
    result = dict(project=state["id"], revision=state["revision"], queue=q["id"],
                  counts=q["counts"], next=q["next"], used=q["used"], paused=q["paused"],
                  estimate_bytes=sum(t["estimate"] for t in tasks.values() if t["state"] in ("queued","retake")),
                  review={k:[c["folder"] for c in t["candidates"]] for k,t in tasks.items()
                          if t["state"] == "review"},
                  warnings={k:dict(camera=t["warnings"], geometry=t["geometry"][t["variant"]])
                            for k,t in tasks.items() if t["geometry"] and (t["warnings"] or
                            t["geometry"][t["variant"]]["risks"] or not t["geometry"][t["variant"]]["complete"]
                            or t["geometry"][t["variant"]]["event"] not in ("inside","partial"))},
                  record=[k for k,t in tasks.items() if t["state"] == "queued"],
                  retake=[k for k,t in tasks.items() if t["state"] == "retake"],
                  issues={k:t.get("error") or t["invalid"] for k,t in tasks.items()
                          if t["state"] in ("blocked","check","stopped")})
    holds=review_holds(tasks)
    if holds:
        result["pending_checks"]={k:v for group in holds.values() for k,v in group.items()}
        result["deferred"]=[]
        for kind in ("record","retake"):
            result["deferred"].extend(k for k in result[kind] if tasks[k].get("demo_sha256") in holds)
            result[kind]=[k for k in result[kind] if k not in result["deferred"]]
        result["next"]="先复核疑似重影、停帧、提示或跳变，同源待录项未消耗次数。"
    if detail:
        result["work"] = q["work"]
        result["tasks"] = tasks
        result["picks"] = {k:t["selected"] for k,t in tasks.items() if t["state"] == "selected"}
    return result


def environment(root):
    local = setup.owned(root)
    cfg = setup.settings(local)
    paths = probes.locations(root, cfg)
    media, _, reason = probes.media(cfg, root)
    need(media, reason)
    return local, paths, media


def prepare(path, state, env, only=None):
    local, paths, media = env
    previous = state.get("queue", {})
    jobs = plan.compile_jobs(state, paths["cs2"], only)
    tasks = plan.discover(local, jobs, media, state["history"], previous)
    for k,t in tasks.items():
        t["estimate"] = plan.estimate(jobs, [k])
    work = dict(mode=state["workflow"]["mode"], music=state["music"]["sha256"] if state["music"] else None,
                review=state["workflow"]["review"], delivery=state["workflow"]["delivery"],
                order=list(state["clips"]), sections={}, transitions=[])
    for key, clip in state["clips"].items():
        work["sections"][key] = dict(plan=clip["plan"]["sha256"], shots=clip["order"],
                                     design=clip["board"]["digest"] if clip["board"] else None,
                                     kills=[x["tick"] for x in clip["kills"]])
    for a,b in zip(work["order"],work["order"][1:]):
        work["transitions"].append([a+"/"+work["sections"][a]["shots"][-1],
                                    b+"/"+work["sections"][b]["shots"][0]])
    state["queue"] = dict(schema="cs2-production/1", id=uuid.uuid4().hex[:16], only=only, work=work,
                          used=previous.get("used", 0), paused=False, tasks=tasks)
    checkpoint(path, state, "prepare")


def bind(state, env):
    q = current(state)
    jobs = plan.compile_jobs(state, env[1]["cs2"], q["only"])
    need(list(jobs) == list(q["tasks"]) and all(
        all(t.get(field) == value for field,value in jobs[k]["info"].items())
        for k,t in q["tasks"].items()), "任务、机位或地图依据有变，请重新离线准备。")
    return jobs


def register(state, clip, folder, owner):
    path = folder/"capture.json"
    found = [a for a in state["assets"] if a["kind"] == "take" and Path(a["path"]) == path]
    if found:
        need(found[0]["clip"] == clip, "该实录已绑定另一片段。")
    else:
        project.apply(state, "take", str(path), clip, None, owner)


def decide(path, state, env, key, name, verdict):
    """An inspected visual defect can schedule a different camera, never authorize one."""
    q = current(state)
    need(key in q["tasks"] and verdict in plan.VISUAL | {"keep", "minor"}, "复核目标或结论无效。")
    task = q["tasks"][key]
    need(task["state"] == "review", "仅复核待选原片。")
    row = next((c for c in task["candidates"] if c["folder"] == name), None)
    need(row and re.fullmatch(plan.FOLDER, name), "不属于当前待选素材。")
    spec = bind(state, env)[key]
    folder = guard.plain(env[0], "takes", name)
    entry = plan.source_entry(spec, row["variant"], name)
    result = batch.verify_result(folder, entry, spec["plan"]["sha256"])
    need(storyboard.digest(result) == row["digest"], "复核前原片或记录已变。")
    if verdict in ("keep", "minor"):
        register(state, task["clip"], folder, "共用")
        task.update(state="selected", selected=name, post_review=verdict == "minor")
        action = "select"
    else:
        task["candidates"].remove(row)
        action = "reject"
        if not task["candidates"]:
            if task["variant"] < task["alternatives"]:
                task.update(state="retake", variant=task["variant"]+1)
            else:
                task.update(state="blocked", error="没有符合约束的备用机位，保留原片并复核设计。")
    checkpoint(path, state, action, task=key, folder=name, verdict=verdict,
               binding=task["binding"], variant=row["variant"])


def selections(state, jobs, select, retakes, limit):
    """Authority is supplied per invocation. Persist consumption, never permission."""
    q = current(state)
    mode = state["workflow"]["mode"]
    need(not state["delivery"] and not state["approved_cut"], "已确认或交付，请先明确改版范围。")
    if mode != "A":
        need(state["design"] and state["approved_design"] == state["design"]["revision"],
             "未确认当前全片设计。")
    need(not any(t["state"] in ("running","stopped","check","blocked") for t in q["tasks"].values()),
         "存在未核对的异常，不能继续实录。")
    ids = select + retakes
    need(ids and len(set(ids)) == len(ids) and set(ids) <= set(jobs), "需要明确且不重复的本次任务编号。")
    need(type(limit) is int and limit >= 0 and (not retakes or q["used"]+len(retakes) <= limit),
         "本次补拍超过作品已授权总上限。")
    for key in ids:
        t = q["tasks"][key]
        need(t["state"] == ("retake" if key in retakes else "queued"), "指定任务不是本次待录或待补拍项。")
        need(jobs[key]["board"]["stage"] == "review" and
             (mode == "A" or state["clips"][t["clip"]]["board"]), "本片段缺少终版分镜。")
        if key in retakes:
            need(0 < t["variant"] <= t["alternatives"] and any(
                e["action"] == "reject" and e["task"] == key and e["binding"] == t["binding"]
                and e["variant"] == t["variant"]-1 and e["verdict"] in plan.VISUAL
                for e in state["history"]), "缺少有效的补拍依据或备用机位。")
        else:
            need(t["variant"] == 0, "不能将补拍当作首拍。")
    return [k for k in jobs if k in ids]


class Live:
    """The only adapter allowed to call the guarded per-take recorder."""
    def __init__(self, env):
        self.local, paths, _ = env
        need(self.local == setup.owned(setup.ROOT) and all(paths.values()), "请检查本机项目和采集环境。")
        self.account = str(guard.active_user())
        need(self.account != "0", "请先登录 Steam。")
        self.profile = guard.Guard(paths["steam"], self.local, self.account)
        self.baseline = self.check()

    def check(self):
        guard.game_closed()
        need(str(guard.active_user()) == self.account and not self.profile.status()["pending"],
             "账号或恢复状态异常。")
        snapshot = self.profile.current(self.account), guard.launch_digest(self.profile.steam, self.account)
        if hasattr(self, "baseline"):
            need(snapshot == self.baseline, "正常游戏配置或启动项发生变化。")
        return snapshot

    def preflight(self, spec, entry):
        self.check()
        args = argparse.Namespace(plan=spec["plan_path"], demo=spec["demo"], shot=entry["id"],
                                  camera=None, record=False)
        batch.capture.capture(args, override=entry["override"], account=self.account,
                              expected=(spec["plan"]["sha256"], entry["job"]))

    def record(self, spec, entry, token):
        self.check()
        p, board = spec["plan"], spec["board"]
        folder = guard.plain(self.local, "batches", token)
        folder.mkdir(parents=True)
        report = dict(schema="cs2-batch/1", json_only=True, live=True, jobs=[entry],
                      map=p["map"], round=p["round"], sha256=p["sha256"], navigation=spec["nav"],
                      storyboard=dict(digest=board["digest"], version=board["version"]),
                      estimate=batch.size([entry], spec["demo"].stat().st_size),
                      signature=storyboard.digest([batch.signature(p,[entry]), board["digest"]]))
        args = argparse.Namespace(plan=spec["plan_path"], demo=spec["demo"])
        batch.execute(args, folder, report, self.profile, self.account)
        self.check()
        need(entry["state"] == "done", "当前实录未正常完成。")
        return guard.plain(self.local, "takes", entry["result"]["folder"])


def run(path, state, env, *, record, select=(), retakes=(), limit=0):
    need(record is True, "缺少本次明确的 --record，未启动。")
    q = current(state)
    jobs = bind(state, env)
    labels = selections(state, jobs, list(select), list(retakes), limit)
    held=review_holds(q["tasks"])
    labels=[k for k in labels if jobs[k]["plan"]["sha256"] not in held]
    need(labels,"同一份 Demo 有异常素材待复核，未启动游戏。")
    local, _, media = env
    pause = guard.plain(path.parent, "pause-"+q["id"])
    need(not pause.exists(), "工程已请求暂停。")
    need(shutil.disk_usage(local).free > plan.estimate(jobs, labels)+setup.GiB, "本批预留空间不足。")
    # A second worker may have finished a matching take between planning and recording.
    found = plan.catalog(local, jobs)
    entries = {}
    for k in labels:
        spec = jobs[k]
        entry = deepcopy(spec["choices"][q["tasks"][k]["variant"]])
        need(not any(plan.matches(found, spec, q["tasks"][k]["variant"])),
             "发现相同的实录记录，请先复核，避免重复采集。")
        entries[k] = entry
    adapter = Live(env)
    for k in labels:
        adapter.preflight(jobs[k], entries[k])
    q["paused"] = False
    for k in labels:
        if pause.exists():
            q["paused"] = True
            checkpoint(path, state, "pause")
            break
        if jobs[k]["plan"]["sha256"] in review_holds(q["tasks"]):
            continue
        task = q["tasks"][k]
        token = uuid.uuid4().hex[:16]
        try:
            adapter.check()
            task.update(state="running")
            task["attempts"].append(dict(batch=token, variant=task["variant"]))
            if k in retakes:
                q["used"] += 1
            checkpoint(path, state, "attempt", task=k, batch=token)
            folder = adapter.record(jobs[k], entries[k], token)
            row = plan.candidate(folder, jobs[k], task["variant"], media)
            adapter.check()
            register(state, task["clip"], folder, "本期")
            task["candidates"].append(row)
            task.update(state="review")
            checkpoint(path, state, "recorded", task=k, batch=token, folder=folder.name)
        except BaseException as exc:
            task.update(state="stopped", error=str(exc)[:240] or type(exc).__name__)
            checkpoint(path, state, "stopped", task=k, batch=token)
            raise


def main(argv=None, root=setup.ROOT):
    parser = argparse.ArgumentParser(description="跨回合采集清单。prepare、status、judge 均不启动游戏。",
                                     allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    commands = {}
    for name in ("prepare", "status", "judge", "run"):
        cmd = commands[name] = sub.add_parser(name, allow_abbrev=False)
        cmd.add_argument("id")
        cmd.add_argument("--detail", action="store_true")
        if name != "status":
            cmd.add_argument("--expect", required=True, type=int)
    commands["prepare"].add_argument("--only", nargs="+")
    judge = commands["judge"]
    judge.add_argument("task")
    judge.add_argument("folder")
    judge.add_argument("verdict", choices=sorted(plan.VISUAL | {"keep","minor"}))
    live = commands["run"]
    live.add_argument("--record", action="store_true", required=True)
    live.add_argument("--select", nargs="+", default=[])
    live.add_argument("--retake", nargs="+", default=[])
    live.add_argument("--retake-limit", type=int, default=0)
    args = parser.parse_args(argv)
    if args.command == "status":
        state = project.read(project.location(root, args.id))
    else:
        with project.locked(root, args.id, args.expect, full=args.command != "judge") as (path, state):
            env = environment(root)
            if args.command == "prepare":
                prepare(path, state, env, args.only)
            elif args.command == "judge":
                decide(path, state, env, args.task, args.folder, args.verdict)
            elif args.command == "run":
                run(path, state, env, record=args.record, select=args.select,
                    retakes=args.retake, limit=args.retake_limit)
    print(json.dumps(summary(state, args.detail), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, ImportError,
            StopIteration, OverflowError, subprocess.SubprocessError, configparser.Error) as exc:
        sys.exit("制作任务已停止　"+str(exc))
