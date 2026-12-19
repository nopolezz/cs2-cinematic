"""Separate predicted and recorded paths. No rendering, recording or source replacement."""
from html import escape
from collections import Counter

import capture
import clearance as geo
import projection_run
import setup_env as setup
import storyboard
from cutlist import require


def base(plan,board,msg,mode):
    storyboard.check(plan,board)
    return dict(schema="cs2-clearance/1",mode=mode,storyboard=board["digest"],round=plan["round"],
                map=plan["map"],navigation=msg,near_estimate=geo.NEAR_DISTANCE,
                step=geo.STEP,turn=geo.TURN,shots=[],skipped=[])


def preview(plan,board,jobs,floor,msg):
    result = base(plan,board,msg,"design")
    shots = {s["id"]:s for s in plan["shots"]}
    choices = {s["id"]:s for s in board["shots"]}
    for item in jobs:
        job = item["job"]
        for sid in item["shots"]:
            s = shots[sid]
            if s["kind"]=="pov":
                result["skipped"].append(dict(shot=sid,reason="pov"))
                continue
            keys = capture.camera(job["keys"],None,job["begin"],job["end"])
            record = geo.check_path(s,choices[sid],keys,floor)
            record.update(keys_digest=storyboard.digest(keys),selection=item["id"])
            result["shots"].append(record)
    return result


def recorded(plan,board,tl,local,projection,floor,msg):
    result = base(plan,board,msg,"recorded")
    require(result["storyboard"]==projection["storyboard"]==tl["storyboard"]["digest"]
            and result["round"]==projection["round"]==tl["round"] and plan["sha256"]==tl["sha256"],
            "机位报告与分镜版本不一致。")
    shots = {s["id"]:s for s in plan["shots"]}
    choices = {s["id"]:s for s in board["shots"]}
    for c,seg in zip(tl["clips"],projection["segments"],strict=True):
        s = shots[c["shot"]]
        require(all(c[k]==seg[k] for k in ("shot","source","first","count","fps","origin","kind")),
                "实录区间与投影不一致。")
        if seg["mode"]!="recorded":
            result["skipped"].append(dict(shot=s["id"],index=seg["index"],reason=seg["mode"]))
            continue
        mode,keys = projection_run.evidence(local,plan,s,c)
        require(mode=="recorded" and storyboard.digest(keys)==seg["keys_digest"],
                "实录机位证据缺失或改变。")
        record = geo.check_path(s,choices[s["id"]],keys,floor,seg)
        record.update(index=seg["index"],source=seg["source"],keys_digest=seg["keys_digest"],
                      same_keys=seg.get("same_keys"),fps=c["fps"],first=c["first"],origin=c["origin"])
        result["shots"].append(record)
    return result


LABEL = dict(inside_proxy="进入近似人体",near_clip="估计近裁面相交",margin="接近人体",
             below="低于导航面",grazing="极近地面",close="贴近地面",low="低机位",
             no_mesh="无可用导航网格",off_mesh="离开导航面",discontinuity="地面高度不连续",
             unresolved="没有可信的支撑层",ambiguous="地面层不唯一",held="沿用端点机位",
             no_direction="朝向无法求解",resolution_limit="细分达到上限",outside_track="人物轨迹外",
             not_alive="死亡后不估算",death_transition="死亡过渡",track_gap="轨迹缺口")
ROLES = dict(target="主体",focus="关联人物",ground="地面",path="路径")
PARTS = dict(head="头部",shoulders="肩部",torso="躯干",legs="下肢")
REVIEW = {"inside_proxy","near_clip","below","grazing","margin","close"}


def position(q):
    prefix = f'帧 {q["raw"]} · ' if "raw" in q else ("加密点 · " if q.get("intermediate") else "")
    return prefix+f'T {q["tick"]:.4f}'.rstrip("0").rstrip(".")


def card(s):
    def minimum(key):
        q = s["minimum"].get(key)
        return "无数据" if q is None else f'{q["gap"]:.2f} · {position(q)}'
    lines = []
    stats = Counter()
    for e in s["events"]:
        role,kind = e["label"].split(".")
        title = ROLES[role]+" · "+LABEL[kind]
        stats[title]+=e["samples"]
        extra = ""
        if "worst" in e:
            q = e["worst"]
            extra = f'　最小间距 {q["gap"]:.3f} {PARTS.get(q.get("part"),"")}（{position(q)}）'
        if "clip" in e:
            q = e["clip"]
            extra += f'　近裁面 {PARTS[q["clip_part"]]} {q["clip_gap"]:.3f}（{position(q)}）'
        css = "hot" if kind in REVIEW else ""
        lines.append(f'<li class="{css}">{title}　{position(e["first"])} — {position(e["last"])}'
                     f'　{e["samples"]} 个测点{extra}</li>')
    status = "　".join(f"{k} × {v}" for k,v in stats.items()) or "未触发间距提示"
    if not s["complete"]:
        status = "采样未完成，需复核　"+status
    status = escape(status)
    if any(e["label"].split(".")[1] in REVIEW for e in s["events"]) or not s["complete"]:
        status = f'<span class="hot">{status}</span>'
    if "same_keys" in s:
        status += "　"+{True:"机位与预演相同",False:"机位不同，已按实录核对",None:"无对应预演"}[s["same_keys"]]
    return f"""<section><h2>{escape(s['shot'])} · {escape(s['purpose'])}</h2>
<p>{s['counts']['base']}/{s['expected']} 个基础测点　另加 {s['extra']} 个中间点　人物缓冲 {s['margin']:g}</p>
<p>最小主体净距　{minimum("target")}<br>最小关联人物净距　{minimum("focus")}<br>最低相对高度　{minimum("ground")}</p>
<strong>{status}</strong><details><summary>区间详情（{len(lines)}）</summary><ul>{''.join(lines)}</ul></details></section>"""


def page(r):
    title = "实录机位几何复核" if r["mode"]=="recorded" else "录制前机位几何预检"
    unit = "入剪原片帧" if r["mode"]=="recorded" else "分镜 Tick"
    return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{max-width:1040px;margin:4vw auto;padding:0 20px;background:#10171e;color:#f4f7fa;font:15px/1.7 system-ui,sans-serif}
p,li{color:#c1cfdc}h2{font-size:20px}section{padding:16px 0;border-top:1px solid #354550}
strong,a{color:#67e8ca}.hot{color:#ffbe83}summary{cursor:pointer;margin:8px 0}</style>"""+f"""
<title>{title}</title><h1>R{r['round']:02} · {title}</h1>
<p>{escape(r['map'])}　{escape(r['navigation'])}　<a href="clearance.json">几何数据</a></p>
<p>{len(r['shots'])} 段第三人称，以{unit}为基础。跳过 {len(r['skipped'])} 段第一人称或缺机位记录的素材。
加密点是插值估算。区间按首末测点标注。路径完整性与地面、人物数据的可用性分开核对。</p>
<p>单位为游戏世界坐标。人体净距从相机中心算至近似体表，负值表示进入估算范围。
近裁面暂按镜头前 {r['near_estimate']:g} 单位估计。地面仅依据导航网格，不能判定墙壁、箱体或实际模型穿透。仅检查已有轨迹的主体与关联人物。</p>
{''.join(card(s) for s in r['shots'])}</html>"""


def save(dest,r):
    projection_run.save_json(dest/"clearance.json",r)
    setup.commit(dest/"clearance.html",page(r))
    print("机位几何",dest/"clearance.html",flush=True)
