"""Resolve duplicate captures by the approved camera, never by file age."""
from html import escape
import re
import subprocess as sp

from cutlist import require
import setup_env as setup


def choices(values, board):
    enabled = {s["id"] for s in board["shots"] if s["level"] != "optional"}
    picks = {}
    for value in values:
        sid, _, name = value.partition("=")
        require(sid in enabled and sid not in picks
                and re.fullmatch(r"[ST][0-9]{2,4}-CINE[a-f0-9]{12}", name),
                "请为入剪镜头各指定一次 --take S编号=本地素材编号。")
        picks[sid] = name
    return picks


def samples(shot, kills=()):
    spec = shot["edit_choice"].get("post", {})
    lo, hi = spec.get("trim", (shot["in_tick"], shot["out_tick"]+1))
    anchor = min(max(shot["event_tick"], lo), hi-1)
    # Reverse shots can replay several kills owned by a different POV shot.
    ticks = {anchor, *(k["tick"] for k in kills if lo <= k["tick"] < hi)}
    for tick in (lo + (hi-lo)//8, hi-1-(hi-lo)//8):
        if all(abs(tick-other) >= 4 for other in ticks):
            ticks.add(tick)
    return sorted(ticks)


def still(media, folder, item, tick, dest):
    # Seek on the actual recording clock, including a possible late START.
    origin, = [int(x.split()[1]) for x in item["events"] if x.startswith("START ")]
    fps = item["job"]["fps"]
    pos = (tick-origin)*fps/64
    require(fps in (240, 480) and 0 <= pos < item["usable_source_frames"], "超出实录范围")
    raw = setup.checked(setup.checked(folder/"raw")/"take0000")
    video = setup.checked(raw/"video.mp4")
    sp.run([media/"ffmpeg.exe", "-nostdin", "-v", "error", "-n",
            "-ss", str(int(pos)/fps), "-i", video, "-frames:v", "1", "-an",
            "-vf", "scale=640:360", "-q:v", "3", dest], check=True, timeout=30)
    require(dest.is_file() and dest.stat().st_size > 0, "没有画面")


def comparison(media, dest, groups, kills=()):
    parts = ['<!doctype html><meta charset="utf-8"><title>补录对照</title>',
             '<style>body{background:#101720;color:#eef3f5;font:16px/1.7 system-ui;margin:3%}'
             'figure{width:31%;margin:0 1%;display:inline-block}img{width:100%}b{color:#8ee7ca}</style>',
             '<h1>同一动作的不同录制</h1><p>按 Demo 时刻对齐。检查画面四周、人物和命中瞬间。机位匹配只说明参数一致。</p>']
    for shot, rows, selected in groups:
        sid = shot["id"]
        parts.append(f'<h2>{escape(sid)} · {escape(selected or "待选片")}</h2>')
        for folder, item, reason in rows:
            parts.append(f'<p><b>{escape(folder.name)}</b>　{escape(reason)}</p>')
            for tick in samples(shot, kills):
                name = f'{sid}-{folder.name}-{tick}.jpg'
                try:
                    still(media, folder, item, tick, dest/name)
                    pic = f'<img src="{name}">'
                except (ValueError, OSError, IndexError, KeyError, TypeError, sp.SubprocessError):
                    pic = "抽帧失败，请核实原片"
                parts.append(f'<figure>{pic}<figcaption>Tick {tick}</figcaption></figure>')
    setup.commit(dest/"retakes.html", "".join(parts))
    print("补录同帧对照", dest/"retakes.html", flush=True)


def resolve(plan, board, matches, picks, review, media, new_folder):
    import consistency
    import post
    groups, pending = [], []
    for shot in post.decisions(plan, board):
        sid, spec = shot["id"], shot["edit_choice"]
        if spec["level"] == "optional":
            continue
        options = matches.get(sid, [])
        if sid not in picks and len(options) < 2:
            continue
        exact, rows, valid = [], [], {}
        for option in sorted(options, key=lambda row: row[1].name):
            _, folder, item = option
            status, reason = consistency.camera_status(plan, shot, spec, item)
            rows.append((folder, item, reason))
            if status == "match":
                exact.append(folder.name)
            if status in ("match", "unknown"):
                valid[folder.name] = option
        name = picks.get(sid)
        if name is not None:
            require(name in valid, sid+" 指定素材不存在、身份或机位不符。")
        elif len(exact) == 1:
            name = exact[0]
        else:
            pending.append(sid)
        if name:
            matches[sid] = [valid[name]]
            print("本版选片", sid, name)
        if len(options) > 1:
            groups.append((shot, rows, name))
    if groups and (review or pending):
        comparison(media, new_folder(), groups, plan.get("kills", ()))
    require(not pending, "同一镜头存在多个版本，请复看后用 --take 镜头编号=素材编号 指定 "+"、".join(pending))
