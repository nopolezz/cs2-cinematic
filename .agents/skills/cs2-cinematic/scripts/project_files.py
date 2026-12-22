"""Small private references for projects. No audio/video is copied or executed."""
from __future__ import annotations

import hashlib
from pathlib import Path

from demo_index import enemy_kill, fingerprint, need, select_player, select_round
import setup_env as setup
import storyboard


MUSIC = {".mp3", ".flac", ".m4a", ".aac", ".wav", ".ogg", ".opus", ".aiff"}
MOVIE = {".mp4", ".mov", ".mkv"}


def safe_file(value):
    p = Path(value).absolute()
    need(not str(p).startswith(("\\\\", "//")) and ":" not in str(p)[len(p.drive):]
         and ".." not in p.parts and not p.is_reserved(), "请指定本机普通文件。")
    for node in reversed(p.parents):
        setup.checked(node)
    need(setup.checked(p).is_file(), f"文件缺失，请核实原件 {p.name}")
    return p


def stamp(path):
    info = path.stat()
    return info.st_size, info.st_mtime_ns


def reference(value, suffixes, owner="待核实"):
    p = safe_file(value)
    size, modified = stamp(p)
    need(size and p.suffix.lower() in suffixes, f"文件为空或格式不符 {p.name}")
    if p.suffix.lower() == ".dem":
        digest = fingerprint(p)
    else:
        h = hashlib.sha256()
        with p.open("rb") as f:
            while block := f.read(2**20):
                h.update(block)
        digest = h.hexdigest()
    need(stamp(p) == (size, modified), "登记时文件发生变化，请重新核对。")
    return dict(path=str(p), size=size, modified=modified, sha256=digest, owner=owner)


def verify(ref, full=False):
    p = safe_file(ref["path"])
    if full or stamp(p) != (ref["size"], ref["modified"]):
        need(reference(p, {p.suffix.lower()})["sha256"] == ref["sha256"],
             f"文件内容有变，禁止沿用旧决定 {p.name}")
    return p


def record_json(value, owner="待核实"):
    ref = reference(value, {".json"}, owner)
    data = storyboard.read(Path(ref["path"]))
    need(isinstance(data, dict), "需要 JSON 对象。")
    verify(ref)
    return ref, data


def source(state, digest):
    hits = [d for d in state["demos"] if d["sha256"] == digest]
    need(len(hits) == 1, "该文件没有对应的工程 Demo。")
    return hits[0]


def add_demo(state, value, owner="待核实"):
    item = reference(value, {".dem"}, owner)
    need(not any(d["sha256"] == item["sha256"] for d in state["demos"]), "同一份 Demo 已登记。")
    state["demos"].append(dict(item, index=None))


def add_index(state, path):
    ref, meta = record_json(path)
    need(meta["schema"] == "cs2-index/1" and meta["rounds"], "索引格式不符或没有完整回合。")
    demo = source(state, meta["sha256"])
    if demo["index"]:
        need(demo["map"] == meta["map"] and demo["rounds"] == len(meta["rounds"]),
             "同一份 Demo 的索引不一致。")
    else:
        demo.update(index=ref, map=meta["map"], rounds=len(meta["rounds"]))
    return meta


def kill_info(event):
    return dict(tick=event["tick"], victim=event["actor"]["id"], weapon=event["weapon"],
                headshot=bool(event.get("headshot")))


def add_plan(state, value):
    ref, plan = record_json(value)
    need(plan["schema"] == "cs2-capture-plan/1", "录制计划格式不符。")
    demo = source(state, plan["sha256"])
    if demo["index"]:
        meta = storyboard.read(verify(demo["index"], True))
    else:
        meta = add_index(state, Path(ref["path"]).with_name("index.json"))
    need(meta["sha256"] == plan["sha256"] and meta["map"] == plan["map"], "计划与比赛不匹配。")
    person = select_player(meta, state["player"] or plan["player"]["id"])
    need(person["id"] == plan["player"]["id"], "计划中的选手不符合工程主视角。")
    row = select_round(meta, plan["round"], plan["round_start"])
    lo, hi = plan["range"]
    need(row["start"] <= lo < hi <= row["end"] == plan["round_end"], "回合范围不符。")
    kills = [kill_info(e) for e in row["events"] if lo <= e["tick"] <= hi
             and enemy_kill(e) and e["attacker"]["id"] == person["id"]]
    need(kills == [kill_info(e) for e in plan["kills"]]
         and all(e["attacker"]["id"] == person["id"] for e in plan["kills"]), "击杀与原始索引不匹配。")
    shots = [s["id"] for s in plan["shots"]]
    need(shots and len(shots) == len(set(shots)), "需要唯一的镜头编号。")
    for old in state["clips"].values():
        if old["demo"] == plan["sha256"] and old["start"] == row["start"] and old["player_id"] == person["id"]:
            a, b = old["range"]
            need(hi < a or b < lo, "同回合的这段高光已经登记，请沿用原片段。")
    key = f'P{len(state["clips"])+1:02}'
    state["clips"][key] = dict(plan=ref, board=None, demo=plan["sha256"], map=meta["map"],
                               round=plan["round"], start=row["start"], range=[lo, hi],
                               player=person["name"], player_id=person["id"],
                               kills=kills, shots=shots,
                               order=[s["id"] for s in plan["shots"] if s["priority"] == "A"])
    return key


def add_board(clip, path):
    ref, board = record_json(path)
    storyboard.check(storyboard.read(verify(clip["plan"], True)), board)
    if clip["board"]:
        need(board["parent"] == clip["board"]["digest"]
             and board["version"] == clip["board"]["version"] + 1, "请在当前分镜上修订。")
    clip["board"] = dict(ref, digest=board["digest"], version=board["version"], stage=board["stage"])
    clip["order"] = [s["id"] for s in board["shots"] if s["level"] != "optional"]


def take_reference(clip, value, owner):
    ref, capture = record_json(value, owner)
    plan = storyboard.read(verify(clip["plan"], True))
    code, job = capture["selection"], capture["job"]
    is_shot = code.startswith("S")
    matches = [x for x in plan["shots" if is_shot else "takes"] if x["id"] == code]
    need(len(matches) == 1 and capture["sha256"] == clip["demo"], "素材与回合计划不符。")
    item = matches[0]
    same_player = (job["steam"] == clip["player_id"] if job.get("steam") else
                   job["name"].strip().casefold() == clip["player"].strip().casefold())
    need(job["begin"] == item["in_tick" if is_shot else "start_tick"] and
         job["end"] == item["out_tick" if is_shot else "end_tick"] + 1 and
         job["fps"] == item["fps"] and same_player, "素材时间、帧率或主体不符。")
    need(capture.get("source", {}).get("frames", 0) > 0 and capture.get("audio_seconds", 0) > 0,
         "实录缺少视频或原声验收记录。")
    raw = Path(ref["path"]).parent/"raw"/"take0000"
    return dict(ref, selection=code, begin=job["begin"], end=job["end"],
                video=reference(raw/"video.mp4", MOVIE, owner),
                audio=reference(raw/"audio.wav", {".wav"}, owner),
                shots=[code] if is_shot else item["shots"])


def active_refs(state):
    for source_ref in state["demos"]:
        yield source_ref
        if source_ref["index"]:
            yield source_ref["index"]
    for clip in state["clips"].values():
        yield clip["plan"]
        if clip["board"]:
            yield clip["board"]
    for field in ("music", "review", "delivery"):
        if state[field]:
            yield state[field]
    for asset in state["assets"]:
        yield asset
        if asset["kind"] == "take":
            yield asset["video"]
            yield asset["audio"]
