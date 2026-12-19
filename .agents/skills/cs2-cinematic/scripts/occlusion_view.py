"""Small offline evidence sheet. Not a final QC decision."""
from html import escape
from pathlib import Path
import subprocess as sp

import setup_env as setup

NAMES = dict(head="头部", shoulders="肩部", chest="胸部", torso="躯干", legs="下肢",
             focus="关联人物", tracked_head="视觉头部", hands="手部", weapon="武器",
             movement="跑动", face_detail="面部细节", firing_line="枪线", grenade="道具",
             impact="受击", opponent_view="敌方视野", spatial_relation="空间关系", bomb="炸弹",
             ending="收尾", reaction="受闪动作", intent="镜头目的")
TITLES = dict(entry_candidate="疑似前景揭示入场", action_candidate="符合动作遮挡特征",
              environment_candidate="疑似环境遮挡", local_candidate="头部局部变化",
              unknown="头部证据不足", no_head="头部范围不可测", small="人体分区过小",
              regional_change="保护区域变化", light_change="全画面明暗变化", observed="有观测",
              head_gap="头部缺少可靠定位")
STYLE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>分镜与遮挡线索</title>
<style>
body{background:#10161d;color:#f3f6fa;max-width:1280px;margin:auto;padding:3vw;font:15px/1.65 system-ui,sans-serif}
a,strong{color:#63e9d0}p,figcaption,li{color:#c5d0dc}section{border-top:1px solid #36414c;margin:25px 0}
article{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr));gap:12px}
figure{margin:0}div{position:relative}img,svg{display:block;width:100%}svg{position:absolute;inset:0}
input:not(:checked)~section svg{display:none}summary{cursor:pointer}details{margin-top:12px}
</style>"""


def select(part):
    samples = part["samples"]
    if not samples:
        return []
    events = [e for e in part["events"] if e["hint"] not in ("small","no_head")]
    if not events:
        return [samples[len(samples)//2]]
    best = max(events,key=lambda e:(e["hint"].endswith("candidate"),e["samples"]))
    group = [q for q in samples if best["start"]<=q["raw"]<=best["last"]]
    middle = max(group,key=lambda q:(len(q["background"]),len(q["changed"]),
                                      -abs(q["raw"]-group[len(group)//2]["raw"])))
    left = [q for q in samples if q["raw"]<best["start"]]
    right = [q for q in samples if q["raw"]>best["last"]]
    return [q for q in (left[-1] if left else None, middle, right[0] if right else None) if q]


def pictures(media, dest, tl, projection, evidence):
    for clip,s,t in zip(tl["clips"], projection["segments"], evidence["segments"],strict=True):
        if t["mode"]!="recorded":
            continue
        if any(clip[k]!=t[k] for k in ("source","first","count","fps","shot")):
            raise ValueError("抽帧素材与分区证据不匹配。")
        known = {s["frames"][p["local"]]["raw"]:p["file"] for p in s["samples"]}
        wanted = [r["raw"] for r in select(t)]
        missing = [n for n in wanted if n not in known]
        if missing:
            expr = "+".join(f"eq(n,{n})" for n in missing)
            stem = "zone-%03d-"%t["index"]
            sp.run([media/"ffmpeg.exe","-v","error","-nostdin","-n","-xerror","-threads","4",
                    "-i",Path(clip["path"])/"video.mp4","-an","-vf",f"select='{expr}',scale=960:540:flags=area",
                    "-fps_mode","passthrough","-frames:v",str(len(missing)),"-q:v","2",dest/(stem+"%02d.jpg")],
                   check=True,timeout=160)
            known.update({n:stem+f"{j:02d}.jpg" for j,n in enumerate(missing,1)})
        t["pictures"] = []
        for n in wanted:
            if not (dest/known[n]).stat().st_size:
                raise ValueError("分区证据缺帧。")
            t["pictures"].append(dict(raw=n,file=known[n]))


def figure(part, picture):
    q = next(r for r in part["samples"] if r["raw"]==picture["raw"])
    boxes = []
    for name,z in q["zones"].items():
        if z["state"]!="sample" or name not in (*part["policy"]["protected"],"tracked_head"):
            continue
        x,y,u,v = z["box"]
        color = "#ffbc54" if name=="tracked_head" else "#63ffe1"
        boxes.append(f'<rect x="{x}" y="{y}" width="{u-x}" height="{v-y}" stroke="{color}" '
                     f'fill="none" stroke-width="4"><title>{NAMES[name]}</title></rect>')
    return (f'<figure><div><img src="{escape(picture["file"])}" alt="原片抽样">'
            f'<svg viewBox="0 0 1920 1080">{"".join(boxes)}</svg></div>'
            f'<figcaption>原片 {q["raw"]}　{TITLES[q["signal"]]}</figcaption></figure>')


def page(r):
    cards = []
    for t in r["segments"]:
        if "events" not in t:
            continue
        p = t["policy"]
        coverage = "　".join(f"{NAMES[k]} {v.get('sample',0)}/{len(t['samples'])}" for k,v in t["coverage"].items())
        manual = "、".join(NAMES.get(k,escape(k)) for k in p["manual"]) or "动作辨识度"
        items = []
        for e in t["events"]:
            m = e["evidence"]
            regions = "、".join(NAMES[k] for k in e["affected"])
            suffix = f"　保护区变化涉及{regions}" if regions else ""
            items.append(f'<li>原片 {e["start"]}–{e["last"]}　{TITLES[e["hint"]]}{suffix}　'
                         f'{e["samples"]} 个采样点，其中多区跟随背景 {m["background"]}，'
                         f'上身运动符合投影 {m["body_support"]}，多区外观变化 {m["changed"]}</li>')
        images = "".join(figure(t,pic) for pic in t.get("pictures",[]))
        notes = "、".join(dict.fromkeys(TITLES[e["hint"]] for e in t["events"])) or "未触发变化提示"
        if any(v.get("sample",0)<len(t["samples"]) for v in t["coverage"].values()):
            notes += " · 保护区域存在不可测样本"
        if not t["samples"]:
            notes = "无可用测点"
        cards.append(f'<section><h2>{escape(t["shot"])} · {escape(p["purpose"])}</h2>'
                     f'<p>{escape(p["framing"])}　另需核实 {manual}</p><p>保护区域可测样本　{coverage}</p>'
                     f'<p><strong>{notes}</strong></p><article>{images}</article>'
                     f'<details><summary>查看 {len(items)} 组线索</summary><ul>{"".join(items)}</ul></details></section>')
    return STYLE+f"""
<h1>第 {r['round']} 回合 · 分镜与遮挡线索</h1>
<p>{len(cards)} 段实录第三人称，跳过 {len(r['segments'])-len(cards)} 段。青框为可测的保护区域，橙框为视觉头部候选。
可测仅指区域位置和尺寸允许取样，不代表人物可见。范围按首末采样点标注，不推断中间每帧。</p>
<p><a href="tracking.html">追踪</a>　<a href="projection.html">时间映射</a>　<a href="occlusion.json">分区数据</a></p>
<input type="checkbox" id="show" checked><label for="show">显示保护区域</label>
{''.join(cards)}</html>"""


def save(media,dest,tl,projection,evidence):
    from projection_run import save_json
    pictures(media,dest,tl,projection,evidence)
    save_json(dest/"occlusion.json",evidence)
    setup.commit(dest/"occlusion.html",page(evidence))
    print("遮挡证据",dest/"occlusion.html",flush=True)
