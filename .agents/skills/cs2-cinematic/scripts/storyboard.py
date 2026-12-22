"""01-A. Versioned offline director decisions. No game, media or capture adapters."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
from html import escape
import json
from pathlib import Path
import re
import sys
import tempfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import camera_motion
import post


LEVELS = {"required": "必须保留", "flexible": "允许优化", "optional": "可选"}
ADJUST = {"height": "高度", "distance": "距离", "fov": "视场角", "pace": "节奏",
          "focus": "焦点", "grade": "光色", "cut": "切点"}
FIELDS = {"purpose": "目的", "action": "动作", "framing": "构图", "movement": "运镜",
          "entry": "入点", "exit": "出点", "speed": "变速", "audio": "原声",
          "look": "光色与焦点", "fallback": "备选处理"}
SCHEMA = "cs2-storyboard/1"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def read(path):
    def unique(pairs):
        result = dict(pairs)
        require(len(pairs) == len(result), "JSON 含重复字段，请检查镜头编号。")
        return result
    return json.loads(path.read_text("utf-8-sig"), object_pairs_hook=unique)


def words(value, field):
    require(isinstance(value, str) and value.strip() and len(value) <= 1500, field + " 应为非空短文本。")
    return value


def only(data, keys, label):
    require(isinstance(data, dict), label + " 应为对象。")
    extra = set(data) - set(keys)
    require(not extra, label + " 含未知或不可改字段 " + ", ".join(sorted(extra)))


def index(rows, prefix):
    out = {}
    for row in rows:
        key = row["id"]
        require(re.fullmatch(prefix + r"[0-9]{2,4}", key) and key not in out,
                "重复或无效编号 " + key)
        out[key] = row
    return out


def base(plan):
    require(plan["schema"] == "cs2-capture-plan/1" and plan["tick_rate"] == 64,
            "需要本项目的 64 Tick 录制计划。")
    require(re.fullmatch("[a-f0-9]{64}", plan["sha256"]), "Demo 标识无效。")
    shots, takes = index(plan["shots"], "S"), index(plan["takes"], "T")
    require(shots and takes, "空录制计划。")
    kills = [k["tick"] for k in plan["kills"]]
    require(sorted(kills) == kills and len(set(kills)) == len(kills),
            "击杀时刻乱序或重合，无法仅按 Tick 区分，请先核对事件。")
    decisions, owners = {}, {}
    for sid, s in shots.items():
        take = takes[s["source"]]
        a, b, t = s["in_tick"], s["out_tick"], s["event_tick"]
        require(all(type(k) is int for k in (a,b,t)) and
                take["shots"].count(sid) == 1 and s["kind"] == take["kind"]
                and s["target"] == take["target"] and take["start_tick"] <= a <= t <= b <= take["end_tick"],
                sid + " 事件、区间或素材关联异常。")
        hits = s.get("kill_ticks", [])
        if hits:
            lo, hi = s["protect_cut"]
            require(s["kind"] == "pov" and a <= lo <= hits[0] <= hits[-1] <= hi <= b
                    and hits == [k for k in kills if lo <= k <= hi], sid + " 连杀保护区异常。")
            owners[sid] = sid
        pov = s["kind"] == "pov"
        decisions[sid] = dict(
            level="required" if hits or s["priority"] == "A" else "optional",
            purpose=s["title"], action=s["title"],
            framing="保留原生准星与击杀栏" if pov else "主体入画，检查遮挡",
            movement="跟随选手原始视角" if pov else "按候选机位预演",
            entry="动作前留出辨认时间", exit="完成关键动作后切出",
            speed="交火保持自然节奏" if hits else "按相邻动作衔接",
            audio="保留自然原声，避免变速拖音", look="保持相邻镜头光色一致",
            fallback="缺少必需动作时报告，不自行替换", locks=[],
            allow=["grade", "cut"] if pov else ["height", "distance", "fov", "focus", "grade", "cut"],
            after=[], before=[], direct_next=None, estimate_frames=None)
    require([k for sid in owners for k in shots[sid]["kill_ticks"]] == kills,
            "计划未按顺序且唯一地覆盖每次击杀。")
    title = plan["highlights"].get("clutch_state")
    if not title and any(s["kind"] == "approach" for s in shots.values()):
        title = plan["highlights"].get("multikill")
    if title not in {"1v1","1v2","1v3","1v4","1v5","2K","3K","4K","5K"}:
        title = None
    return dict(order=list(shots), shots=decisions, owners=owners,
                graphics=dict(title=title, card=plan["card"], style="沿用项目默认风格",
                              placement="字效居中，卡面左下角，避开关键动作"))


def revise_fields(old, delta, nested=None):
    # An empty object resets this section. Lists and cue definitions are atomic.
    if not isinstance(delta, dict) or not delta:
        return delta
    updated = {**old, **delta}
    if nested in delta:
        updated[nested] = revise_fields(old.get(nested, {}), delta[nested])
    return updated


def merge(intent, patch):
    only(patch, {"shots", "order", "owners", "graphics"}, "修改")
    for name in ("graphics", "owners"):
        only(patch.get(name, {}), set(intent[name]) | ({"design"} if name=="graphics" else set()), name)
        changes = patch.get(name, {})
        if name == "graphics":
            gfx = intent[name]
            for cue in ("title","card"):
                if changes.get(cue, True) is None:
                    gfx.get("design", {}).pop(cue, None)
            if "design" in changes:
                changes["design"] = revise_fields(gfx.get("design", {}), changes["design"])
        intent[name].update(changes)
    if "order" in patch:
        intent["order"] = patch["order"]
    only(patch.get("shots", {}), intent["shots"], "镜头")
    for sid, changes in patch.get("shots", {}).items():
        only(changes, set(intent["shots"][sid]) | {"camera", "post"}, sid)
        if "post" in changes:
            current=dict(intent["shots"][sid].get("post", {}))
            if isinstance(changes["post"],dict) and "flight" in changes["post"]:
                current.pop("pace",None)
            changes["post"] = revise_fields(current, changes["post"], "focus")
        intent["shots"][sid].update(changes)


def compile_shots(plan, intent):
    shots = {s["id"]: s for s in plan["shots"]}
    order, owners = intent["order"], intent["owners"]
    require(isinstance(order, list) and len(order) == len(shots) and set(order) == set(shots),
            "顺序须包含全部候选镜头且不重复，备用镜头请标为可选。")
    gfx = intent["graphics"]
    post.validate_design(gfx, intent["shots"])
    for name in ("placement", "style"):
        words(gfx[name], name)
    if gfx["card"] is not None:
        words(gfx["card"], "卡面名")
    title = gfx["title"]
    require(title is None or (title in (plan["highlights"]["clutch_state"], plan["highlights"]["multikill"])
                             and re.fullmatch("1v[1-5]|[2-5]K", title)), "字效与回合事实不符。")
    protected = {}
    for src, dest in owners.items():
        group = shots[src]
        require(dest in shots and dest not in protected, src + " 击杀归属错误或重复。")
        s = shots[dest]
        lo, hi = group["protect_cut"]
        require(dest == src or (s["kind"] == "shoulder" and s["target"] == group["target"]
                and s["event_tick"] == group["event_tick"] and s["in_tick"] <= lo <= hi <= s["out_tick"]),
                src + " 备选机位没有覆盖同一交火。")
        require(intent["shots"][dest]["level"] == "required", dest + " 承担击杀，不可降级。")
        protected[dest] = dict(group=src, ticks=group["kill_ticks"], interval=[lo, hi])
    require([sid for sid in order if sid in protected] == list(protected), "不允许调换击杀顺序。")
    result = []
    for pos, sid in enumerate(order):
        s, d = shots[sid], intent["shots"][sid]
        if "post" in d:
            post.validate_shot(s,d["post"])
            if sid in protected and "trim" in d["post"]:
                a,b = d["post"]["trim"]
                lo,hi = protected[sid]["interval"]
                require(a<=lo and b>hi,sid+" 入剪边界会丢失交火保护区。")
        if "camera" in d:
            cam = camera_motion.settings(s, d["camera"], plan["sha256"])
            if cam["move"] == "match":
                nxt = d["direct_next"]
                require(nxt in shots and shots[nxt]["kind"] == "pov"
                        and s["target"] == shots[nxt]["target"], sid+" 接第一人称需要同一选手的直接后继。")
                pivot = cam["match_tick"]
                require(shots[nxt]["in_tick"] <= pivot <= shots[nxt]["out_tick"]
                        and pivot <= shots[nxt].get("protect_cut", [pivot])[0],
                        sid+" 回切应在下一镜范围内且不得晚于交火保护区起点。")
        require(d["level"] in LEVELS, sid + " 约束等级错误。")
        for key in FIELDS:
            words(d[key], sid + " " + key)
        for key in ("after", "before", "allow", "locks"):
            v = d[key]
            require(isinstance(v, list) and all(words(x, sid) for x in v)
                    and len(v) == len(set(v)), sid + " " + key + " 需要不重复的列表。")
        require(set(d["allow"]) <= ADJUST.keys(), sid + " 含未知优化项。")
        if s["kind"] == "pov":
            require(not set(d["allow"]).intersection(("height", "distance", "fov")),
                    sid + " 第一人称不能调整自由机位。")
        if d["locks"]:
            require(d["level"] == "required", sid + " 有明确必保要求，不能设为可选或降级。")
        estimate = d["estimate_frames"]
        require(estimate is None or (type(estimate) is int and estimate > 0),
                sid + " 预计成片帧数应为正整数。")
        nxt = d["direct_next"]
        if nxt is not None:
            require(pos+1 < len(order) and order[pos+1] == nxt
                    and intent["shots"][nxt]["level"] != "optional",
                    sid + " 必须直接衔接指定的非可选镜头。")
        for other in d["after"] + d["before"]:
            require(other in shots and (other not in d["after"] or order.index(other) < pos)
                    and (other not in d["before"] or order.index(other) > pos),
                    sid + " 与前后镜头约束冲突。")
            require(d["level"] == "optional" or intent["shots"][other]["level"] != "optional",
                    sid + " 依赖了可省略的镜头 " + other)
        result.append(dict(id=sid, source=s["source"], kind=s["kind"], target=s["target"],
                           focus=s.get("focus"), event_tick=s["event_tick"],
                           window=[s["in_tick"], s["out_tick"]], protection=protected.get(sid),
                           next_candidate=order[pos+1] if pos+1 < len(order) else None, **d))
    require(any(s["level"] != "optional" for s in result), "至少保留一个非可选镜头。")
    import flight
    flight.validate_sequence(plan,result)
    return result

def build(plan, patch=None, previous=None, stage="draft", note="自动初案"):
    require(stage in ("draft", "review"), "仅支持初案和待确认稿。")
    intent = base(plan)
    if previous is not None:
        check(plan, previous)
        merge(intent, deepcopy(previous["brief"]))
    if patch is not None:
        merge(intent, deepcopy(patch))
    shots = compile_shots(plan, intent)
    brief = {}
    default = base(plan)
    for key in ("order", "owners", "graphics"):
        if intent[key] != default[key]:
            brief[key] = intent[key]
    for sid, choice in intent["shots"].items():
        diff = {k: v for k, v in choice.items() if v != default["shots"][sid].get(k)}
        if diff:
            brief.setdefault("shots", {})[sid] = diff
    board = dict(schema=SCHEMA, mode="B", stage=stage, version=previous["version"]+1 if previous else 1,
                 parent=previous["digest"] if previous else None, note=words(note, "修订说明"),
                 plan_digest=digest(plan), sha256=plan["sha256"], map=plan["map"], round=plan["round"],
                 player=plan["player"]["name"], player_id=plan["player"]["id"], tick_rate=plan["tick_rate"],
                 graphics=intent["graphics"], capture=plan["capture"], shots=shots, brief=brief)
    board["digest"] = digest(board)
    return board


def check(plan, board):
    require(board["plan_digest"] == digest(plan), "录制计划有变或串用了其他工程，请重新核对。")
    require(type(board["version"]) is int and board["version"] > 0 and
            (board["parent"] is None if board["version"] == 1 else
             re.fullmatch("[a-f0-9]{64}", board["parent"])), "修订版本信息异常。")
    expected = build(plan, board["brief"], stage=board["stage"], note=board["note"])
    expected.pop("digest")
    expected.update(parent=board["parent"], version=board["version"])
    expected["digest"] = digest(expected)
    require(digest(expected) == digest(board), "分镜与计划、修订内容或摘要不一致，请重新生成。")


def page(b):
    def e(x):
        return escape(str(x))
    def tags(xs):
        return "、".join(map(e, xs)) or "无"
    status = "初案" if b["stage"] == "draft" else "终版待确认"
    gfx = b["graphics"]
    rows = []
    for s in b["shots"]:
        g = s["protection"]
        protect = (f'<p class="hit">保留击杀 {tags(g["ticks"])}　连续保护 {g["interval"][0]}'
                   f'–{g["interval"][1]} Tick</p>') if g else ""
        detail = "".join(f'<div><b>{label}</b>　{e(s[k])}</div>' for k, label in FIELDS.items() if k != "purpose")
        if "post" in s:
            settings=s["post"]
            if "flight" in settings:
                seconds=settings["flight"]["seconds"]
                detail+=f'<div><b>离身 → 归位</b>　{seconds:g} 秒　{round(seconds*120)} 帧　首尾原速</div>'
            if "replay_audio" in settings:
                detail+='<div><b>俯侧回放</b>　保留该机位的空间声，只衰减一次</div>'
            if "tail_audio" in settings:
                detail+='<div><b>收尾</b>　末发原速衰减，保护后续动作</div>'
            detail+=f'<div><b>后期</b>　快门 {settings.get("shutter",270)}°　方向模糊 ×{settings.get("motion",1)}　原声 {settings.get("gain_db",0)} dB</div>'
            detail+='<details><summary>后期参数</summary>'+e(json.dumps(settings,ensure_ascii=False))+'</details>'
        if "camera" in s:
            spec = s["camera"]
            mode = spec.get("move", camera_motion.DEFAULTS.get(s["kind"]))
            label = "原机位锁定" if mode == "locked" else camera_motion.MOVES[mode]["label"]
            detail += '<div><b>机位方案</b>　'+e(label)+'</div>'
            info = str(len(spec["keys"]))+" 个原始关键帧" if mode=="locked" else json.dumps(spec,ensure_ascii=False)
            detail += '<details><summary>指定参数</summary>'+e(info)+'</details>'
        timing = f"预计 {s['estimate_frames']/120:.2f} 秒" if s['estimate_frames'] else "时长待定"
        link = "　直接接入 "+s["direct_next"] if s["direct_next"] else ""
        rows.append(f"""<article id="{s['id']}" data-level="{s['level']}">
<small>{s['id']} · {LEVELS[s['level']]} · {'第一人称' if s['kind']=='pov' else '第三人称'} · {timing}{link}</small>
<h3>{e(s['purpose'])}</h3>{protect}
<div class="grid">{detail}</div><p>必须遵守　{tags(s['locks'])}<br>
可调范围　{tags(ADJUST[k] for k in s['allow'])}</p>
<details><summary>事件、素材与衔接</summary>对象 {e(s['target'])}　关注对象 {e(s['focus'] or '—')}
　事件 {s['event_tick']}　候选素材 {e(s['source'])}　计划区间 {s['window'][0]}–{s['window'][1]} Tick
<br>接在 {tags(s['after'])} 之后　排在 {tags(s['before'])} 之前　下一候选 {e(s['next_candidate'] or '结束')}</details></article>""")
    counts = "　".join(f"{label} {sum(s['level']==k for s in b['shots'])}" for k,label in LEVELS.items())
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>R{b['round']} · {e(b['player'])} · 分镜 V{b['version']}</title>
<style>body{{margin:32px auto;padding:0 4%;max-width:1000px;color:#eaf1f9;background:#10161e;font:15px/1.8 'Microsoft YaHei',sans-serif;overflow-wrap:anywhere}}
small,b,summary{{color:#82e3cf}}article,header{{padding:18px 24px;background:#192533;margin:16px 0;border-radius:10px}}
article[data-level=optional]{{background:#151d27}}article[data-level=required]{{border-left:4px solid #82e3cf}}
h3,h1,p{{margin:6px 0}}summary{{cursor:pointer}}.hit{{color:#ffca89}}.grid{{display:grid;grid-template-columns:1fr 1fr;gap:6px 20px}}
@media(max-width:680px){{.grid{{display:block}}}}</style>
<small>导演模式 B　/　V{b['version']}　/　{status}　/　{b['digest'][:12]}</small>
<h1>{e(b['map'])} · 第 {b['round']} 回合 · {e(b['player'])}</h1>
<div>{counts}</div><header>{e(b['note'])}<p>居中字效　{e(gfx['title'] or '关闭')}　　选手卡面　{e(gfx['card'] or '关闭')}</p>
{e(gfx['style'])}　{e(gfx['placement'])}
{('<details><summary>包装参数</summary>'+e(json.dumps(gfx["design"],ensure_ascii=False))+'</details>') if 'design' in gfx else ''}</header>
仅为离线分镜，无录制授权。必保动作与拍摄对象不可擅换，允许优化的镜头仍须保留，只有可选镜头能省略。候选素材区间不等于成片时长。
{''.join(rows)}</html>"""


def save(root, board, *, json_only=False):
    root.mkdir(exist_ok=True, parents=True)
    dest = root / f"v{board['version']:03}-{board['digest'][:12]}"
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "version"
        stage.mkdir()
        (stage/"storyboard.json").write_text(json.dumps(board, ensure_ascii=False, indent=2,
                                                        allow_nan=False), encoding="utf8")
        if not json_only:
            (stage/"index.html").write_text(page(board), encoding="utf8")
        if dest.exists():
            require((dest/"storyboard.json").read_bytes() == (stage/"storyboard.json").read_bytes(),
                    "已有同版本文件被改动，未覆盖。")
            if not json_only:
                page_file = dest/"index.html"
                if not page_file.exists():
                    with page_file.open("xb") as f:
                        f.write((stage/"index.html").read_bytes())
                require(page_file.read_bytes() == (stage/"index.html").read_bytes(),
                        "已有分镜网页被改动，未覆盖。")
        else:
            stage.rename(dest)
    return dest


def main(argv=None):
    p = argparse.ArgumentParser(description="离线生成或核对 B 模式分镜，不连接录制和渲染。")
    p.add_argument("plan", type=Path)
    p.add_argument("--previous", type=Path)
    p.add_argument("--brief", type=Path)
    p.add_argument("--note")
    p.add_argument("--review", action="store_true")
    p.add_argument("--json-only", action="store_true", help="仅保存分镜数据")
    p.add_argument("--out", type=Path)
    p.add_argument("--check", type=Path)
    args = p.parse_args(argv)
    plan = read(args.plan)
    if args.check:
        require(not any((args.previous,args.brief,args.review,args.out,args.note)), "核对模式不能同时写入。")
        board = read(args.check)
        check(plan, board)
        print("分镜结构核对通过", board["digest"][:12])
        return
    require(not (args.review or args.previous or args.brief) or args.note, "请附上本版说明 --note。")
    board = build(plan, read(args.brief) if args.brief else None,
                  read(args.previous) if args.previous else None,
                  "review" if args.review else "draft", args.note or "自动初案")
    check(plan, board)
    dest = save(args.out or args.plan.parent/"storyboards", board, json_only=args.json_only)
    if not args.json_only:
        print("仅离线分镜", dest/"index.html", sep="\n")
    print(dest/"storyboard.json")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, OSError, KeyError, IndexError, AttributeError) as exc:
        sys.exit("分镜未完成　"+str(exc))
