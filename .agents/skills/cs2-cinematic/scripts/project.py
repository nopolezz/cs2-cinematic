"""Private per-video state for CS2 Cinematic. No launch, rendering or deletion API."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import uuid

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_files as files
import setup_env as setup
import storyboard
import workflow
from demo_index import need


SCHEMA = "cs2-project/1"
ID = r"v-[a-f0-9]{12}"
ASSETS = {"take", "timeline", "batch", "qc", "rhythm", "camera"}
ACTIONS = ASSETS | {"demo", "music", "index", "plan", "board", "order", "ideas", "note", "design",
                    "approve-design", "review", "approve-cut", "delivery", "change", "resolve"}


def text(value):
    need(isinstance(value, str) and 0 < len(value.strip()) <= 4000, "需要简明的非空文字。")
    return value.strip()


def location(root, key, create=False):
    need(re.fullmatch(ID, key), "需要完整作品编号。")
    folder = setup.checked(setup.owned(root, create)/"projects")
    dest = setup.checked(folder/key)
    if create:
        folder.mkdir(exist_ok=True)
        dest.mkdir()
    path = setup.checked(dest/"project.json")
    if not create:
        need(path.is_file() and path.stat().st_nlink == 1, "工程不存在或清单不是独立文件。")
    return path


def read(path):
    state = storyboard.read(path)
    need(state["schema"] == SCHEMA and state["id"] == path.parent.name and
         state["workflow"]["mode"] in workflow.POLICIES and
         len(state["history"]) == state["revision"], "工程标识、版本或记录异常。")
    return state


def save(path, state, action, **event):
    state["revision"] += 1
    state["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    state["history"].append(dict(revision=state["revision"], at=state["updated"], action=action, **event))
    setup.commit(path, json.dumps(state, ensure_ascii=False, allow_nan=False, indent=2) + "\n")
    return state


def new(root, title, policy, demos, *, player=None, goal=None, music=None, ideas=None, plans=()):
    need(policy.get("mode") in workflow.POLICIES, policy.get("question", "请核对工作流。"))
    need(demos, "请提供 Demo。")
    state = dict(schema=SCHEMA, id="v-"+uuid.uuid4().hex[:12], title=text(title), revision=0,
                 workflow=policy, player=text(player) if player else None, goal=text(goal) if goal else None,
                 ideas=text(ideas) if ideas else None, design=None, approved_design=None,
                 demos=[], clips={}, assets=[], changes=[], history=[], review=None, approved_cut=None,
                 delivery=None, music=files.reference(music, files.MUSIC) if music else None)
    for path in demos:
        files.add_demo(state, path)
    for plan in plans:
        files.add_plan(state, plan)
    return save(location(root, state["id"], True), state, "new")


def scope(state, clip, shot):
    """Only edit the requested subject. Adjoining cuts are inspection points."""
    if not clip:
        need(not shot, "不同片段可能都有同一镜号，请给出片段编号。")
        return dict(target="all", check=[])
    order = [f"{k}/{s}" for k, c in state["clips"].items() for s in c["order"]]
    if shot:
        target = f"{clip}/{shot}"
        need(target in order, "不是本版在用镜头，请核对片段和镜号。")
        start = end = order.index(target)
    else:
        target = clip
        positions = [i for i, s in enumerate(order) if s.startswith(clip+"/")]
        need(positions, "没有该片段。")
        start, end = positions[0], positions[-1]
    edges = [order[i]+" → "+order[i+1] for i in (start-1, end) if 0 <= i < len(order)-1]
    return dict(target=target, check=edges)


def invalidate(state, event, design=False):
    # Retain old decisions and references for comparison, never the old sign-off.
    keys = ["review", "approved_cut", "delivery"]
    if design:
        keys.extend(["design", "approved_design"])
    previous = {k: state[k] for k in keys if state[k] is not None}
    if previous:
        event["previous"] = previous
    for k in keys:
        state[k] = None


def apply(state, action, value, clip, shot, owner):
    need(action in ACTIONS, "未知操作。")
    need(not shot or action == "change", "只有局部修改需要指定镜号。")
    need(not clip or action in ASSETS | {"board", "change"}, "此操作不适用片段编号。")
    need(not clip or clip in state["clips"], "没有该片段。")
    event = {}
    if clip:
        event["clip"] = clip
    item = state["clips"].get(clip)
    mode = state["workflow"]["mode"]
    version = state["revision"] + 1
    if action in ("demo", "plan", "music", "ideas", "design", "order"):
        invalidate(state, event, design=True)
    if action == "demo":
        files.add_demo(state, value, owner)
    elif action == "index":
        files.add_index(state, value)
    elif action == "plan":
        event["clip"] = files.add_plan(state, value)
    elif action == "order":
        order = value.split(",")
        need(sorted(order) == sorted(state["clips"]), "请按成片顺序给出所有片段，不要遗漏或重复。")
        need(not state["changes"], "请先复核待修改的相邻切点。")
        event["previous_order"] = list(state["clips"])
        state["clips"] = {key: state["clips"][key] for key in order}
    elif action == "board":
        need(item, "请指定分镜对应的片段。")
        event["previous_board"] = item["board"]
        files.add_board(item, value)
        invalidate(state, event, design=True)
    elif action == "music":
        event["previous_music"] = state["music"]
        state["music"] = files.reference(value, files.MUSIC, owner)
    elif action in ("ideas", "note"):
        event["text"] = text(value)
        if action == "ideas":
            event["previous_ideas"] = state["ideas"]
            state["ideas"] = event["text"]
    elif action == "design":
        need(state["clips"], "请先绑定高光计划。")
        need(mode != "B" or (state["ideas"] and state["music"]), "先核对音乐和创意偏好。")
        state["design"] = dict(revision=version, text=text(value))
    elif action == "approve-design":
        need(state["design"] and not state["approved_design"], "请核对尚待确认的终版设计。")
        state["approved_design"] = state["design"]["revision"]
        event["text"] = text(value)
    elif action in ASSETS:
        need(state["clips"], "请先绑定高光计划。")
        if action == "take":
            need(item, "请指定实录对应的片段。")
            ref = files.take_reference(item, value, owner)
        else:
            ref, _ = files.record_json(value, owner)
        need(not any(a["path"] == ref["path"] for a in state["assets"]), "该记录已登记。")
        state["assets"].append(dict(ref, kind=action, clip=clip, revision=version))
        if action in ("timeline", "rhythm", "camera"):
            invalidate(state, event)
    elif action == "change":
        change = dict(id=f"R{version}", **scope(state, clip, shot), text=text(value))
        state["changes"].append(change)
        event["change"] = change
        invalidate(state, event)
    elif action == "resolve":
        need(any(c["id"] == value for c in state["changes"]), "未找到这项待复核修改。")
        state["changes"] = [c for c in state["changes"] if c["id"] != value]
        event["resolved"] = value
    elif action in ("review", "approve-cut", "delivery"):
        need(state["clips"] and not state["changes"], "缺少片段或仍有待复核的修改。")
        need(mode == "A" or state["approved_design"], "本版设计尚未确认。")
        if action == "approve-cut":
            need(state["review"] and not state["approved_cut"], "请先核对待确认的整片。")
            state["approved_cut"] = state["review"]["sha256"]
            event["text"] = text(value)
        elif action == "review":
            invalidate(state, event)
            state["review"] = files.reference(value, files.MOVIE, owner)
        else:
            if state["workflow"]["review"] or state["review"]:
                need(state["review"] and state["approved_cut"] == state["review"]["sha256"],
                     "先确认当前整片，不能跳过审片直接登记交付。")
            need(not state["delivery"], "已登记交付。需要改版时请先登记修改。")
            state["delivery"] = files.reference(value, files.MOVIE, owner)
    return event


@contextmanager
def locked(root, key, expected, *, full=False):
    path = location(root, key)
    lock = setup.checked(path.with_name(".updating"))
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        raise ValueError("工程正在写入，请检查其他会话后重试。") from None
    try:
        state = read(path)
        need(state["revision"] == expected, "已有更新，请先重读当前工程。")
        for ref in files.active_refs(state):
            files.verify(ref, full=full)
        yield path, state
    finally:
        lock.unlink()


def update(root, key, expected, action, value, *, clip=None, shot=None, owner="待核实"):
    with locked(root, key, expected, full=action in ("approve-design", "approve-cut", "delivery")) as (path, state):
        event = apply(state, action, value, clip, shot, owner)
        return save(path, state, action, **event)


def summary(state):
    return dict(id=state["id"], title=state["title"], revision=state["revision"],
                mode=state["workflow"]["mode"], delivery=state["workflow"]["delivery"],
                demos=len(state["demos"]), clips=len(state["clips"]),
                kills=sum(len(c["kills"]) for c in state["clips"].values()),
                assets=len(state["assets"]), pending=len(state["changes"]),
                next=workflow.next_step(state))


def status(root, key, *, clip=None, full=False, detail=False):
    path = location(root, key)
    state = read(path)
    result = summary(state)
    progress = setup.checked(setup.checked(path.parent/"movie")/"progress.json")
    if progress.is_file():
        movie = storyboard.read(progress)
        result["movie"] = dict(phase=movie["phase"],current=movie.get("revision")==state["revision"],
                               cut=movie["cut"],sampled=len(movie["rendered"]),reused=len(movie["reused"]),
                               copied_video=movie["copy_video"],output=movie.get("path"))
    if state.get("queue"):
        q = state["queue"]
        result["queue"] = dict(id=q["id"], current=q["revision"] == state["revision"],
                               counts=q["counts"], retakes_used=q["used"])
    errors = []
    for ref in files.active_refs(state):
        try:
            files.verify(ref, full)
        except (ValueError, OSError) as exc:
            errors.append(str(exc))
    if errors:
        result.update(blocked=errors, next="核对缺失或变化的文件，暂停复用本工程")
    result["changes"] = state["changes"]
    result["goal"] = state["goal"]
    result["ideas"] = state["ideas"]
    result["design"] = state["design"]["revision"] if state["design"] else None
    result["approved_design"] = state["approved_design"]
    result["approved_cut"] = bool(state["approved_cut"])
    result["last_action"] = state["history"][-1]["action"]
    result["music"] = Path(state["music"]["path"]).name if state["music"] else None
    result["notes"] = [e["text"] for e in state["history"] if e["action"] == "note"][-3:]
    result["segments"] = {k: f'{c["map"]} R{c["round"]:02} {c["player"]} {len(c["kills"])}K'
                          for k, c in state["clips"].items()}
    if clip:
        need(clip in state["clips"], "没有该片段。")
        result["segment"] = state["clips"][clip]
        result["linked"] = [a for a in state["assets"] if a["clip"] == clip]
    elif detail:
        result["state"] = state
    return result


def main(argv=None, root=setup.ROOT):
    parser = argparse.ArgumentParser(description="作品分流与本地续作。只登记和核对，不执行采集或剪辑。")
    sub = parser.add_subparsers(dest="command", required=True)
    route = sub.add_parser("route")
    route.add_argument("request")
    create = sub.add_parser("new")
    create.add_argument("title")
    create.add_argument("--request", default="")
    for cmd in (route, create):
        cmd.add_argument("--mode", choices=list(workflow.POLICIES))
        cmd.add_argument("--output", choices=("1080p120", "4K120"))
    create.add_argument("--demo", action="append", required=True)
    create.add_argument("--plan", action="append", default=[])
    for flag in ("player", "goal", "music", "ideas"):
        create.add_argument("--"+flag)
    sub.add_parser("list")
    show = sub.add_parser("status")
    show.add_argument("id")
    show.add_argument("--verify", action="store_true", help="按内容复核全部在用文件")
    fields = show.add_mutually_exclusive_group()
    fields.add_argument("--clip")
    fields.add_argument("--detail", action="store_true")
    edit = sub.add_parser("update")
    edit.add_argument("id")
    edit.add_argument("--expect", type=int, required=True)
    edit.add_argument("action", choices=sorted(ACTIONS))
    edit.add_argument("value")
    edit.add_argument("--clip")
    edit.add_argument("--shot")
    edit.add_argument("--owner", default="待核实", choices=["待核实", "本期", "共用"])
    args = parser.parse_args(argv)
    if args.command == "list":
        folder = setup.checked(setup.owned(root)/"projects")
        result = []
        for path in sorted(folder.glob("v-*")):
            if re.fullmatch(ID, path.name):
                try:
                    result.append(summary(read(location(root, path.name))))
                except (OSError, ValueError, TypeError, KeyError):
                    result.append(dict(id=path.name, error="清单需核实"))
    elif args.command == "status":
        result = status(root, args.id, full=args.verify, clip=args.clip, detail=args.detail)
    elif args.command == "update":
        state = update(root, args.id, args.expect, args.action, args.value,
                       clip=args.clip, shot=args.shot, owner=args.owner)
        result = summary(state)
        # The project commit stands even if the external personal store is offline.
        if root==setup.ROOT and args.action in ("change","approve-cut"):
            try:
                import feedback
                with locked(root,args.id,state["revision"]) as (_,current):
                    delta=feedback.reconcile(current)
                if delta:
                    result["learning"]=delta
            except (ImportError,OSError,ValueError,KeyError,TypeError,AttributeError,IndexError,StopIteration):
                result["learning_pending"]="工程已登记，核对私人库后用 feedback.py sync 重试。"
    else:
        result = workflow.route(args.request, args.mode, args.output)
        if args.command == "new" and result["mode"]:
            result = summary(new(root, args.title, result, args.demo, player=args.player,
                                 goal=args.goal, music=args.music, ideas=args.ideas, plans=args.plan))
    print(json.dumps(result, ensure_ascii=False))
    return 1 if isinstance(result, dict) and result.get("blocked") else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError) as exc:
        sys.exit("工程操作未完成　" + str(exc))
