"""Local, self-contained review for the editor and the user."""
from html import escape
import json

import consistency as cc
import setup_env as setup

labels={"pass":"已核对","error":"存在偏差","review":"待核对","different":"轨迹不同",
        "match":"相符","unknown":"证据不足"}


def source_text(item):
    label={"specified":"指定批次","historical":"历史批次","library":"旧库本地原片",
           "capture":"本地实录","unknown":"来源待核对"}[item["kind"]]
    if item.get("batch"):
        label+=" "+item["batch"]
    if item.get("version"):
        label+=f' · V{item["version"]}'
    if item.get("signature"):
        label+=" · 任务摘要 "+item["signature"][:12]
    if item["legacy"] and item["kind"]!="library":
        label+=" · 旧库"
    take=item.get("take","")
    return (f'<div class="{item["status"]}">{escape(label)}</div><small>{escape(take)}'
            f'　原片帧 {item["first"]}–{item["first"]+item["count"]-1}</small>')


def page(r):
    rows=[]
    for s in r["shots"]:
        rows.append(f'<tr><th>{escape(s["id"])}</th><td>{escape(s["action"])}</td>'
                    f'<td>{s["start"]}–{s["end"]-1}</td><td class="{s["camera"]}">'
                    f'{escape(s["detail"])}</td><td>{"".join(source_text(item) for item in s.get("sources",[]))}</td></tr>')
    issues="".join(f'<li class="{i["severity"]}">{escape(i["area"])} {escape(i["shot"])}'
                   f'　{escape(i["message"])}</li>' for i in r["issues"])
    m=r.get("media")
    detail="仅核对时间线。未核对成片文件。" if r["phase"]=="timeline" else "缺少完整成片证据，见下方记录。"
    samples=""
    if m:
        for item in m.get("overlays",[]):
            samples+=f'<figure style="margin:8px 0"><img style="max-width:100%;width:330px" src="{escape(item["file"])}" alt="包装区域"><figcaption>第 {item["frame"]} 帧 · 分镜要求 {escape(item["expected"])}</figcaption></figure>'
        detail=(f'完整解码 {m["decoded"]:,} 帧　·　画面抽样 {len(m["pictures"])} 帧　·　'
                f'开火原声 {len(m["audio"]["fire"])} 处　·　整轨相似度 {m["audio"]["score"]}')
    state=cc.status(r)
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>R{r['round']:02} · 执行核对</title>
<style>body{{background:#101620;color:#dae4f4;font:15px/1.7 "Microsoft YaHei UI",sans-serif;max-width:1050px;margin:auto;padding:4%}}
h1,h2{{color:white}}table{{width:100%;border-collapse:collapse}}th,td{{padding:10px;text-align:left;border-bottom:1px solid #324052}}
a,.match,.pass{{color:#75e6c6}}.error,.different{{color:#ffa88f}}.review,.unknown{{color:#efd391}}
p{{color:#b5c4d9}}li{{margin:6px 0}}section{{overflow:auto;background:#192334;padding:16px;border-radius:12px}}</style>
<small>CS2 CINEMATIC　/　01-D　/　V{r["version"]}　{r["digest"][:12]}</small>
<h1>R{r['round']:02} 执行核对　<span class="{state}">{labels[state]}</span></h1>
<p>{len(rows)} 镜 · {r["segments"]} 段素材 · {r["frames"]:,} 帧 · {r["kills"]} 次击杀 · {r["overlays"]} 次入场</p>
<section>{detail}<p>画面按片段中点及事件帧抽样，原声与重算 PCM 对照。结果不证明每个像素、视觉创意或听感完全一致。</p>
<a href="consistency.json">查看机器核对记录 ↗</a><div style="display:flex;gap:12px;flex-wrap:wrap">{samples}</div></section>
<h2>需要关注</h2><ul>{issues or "<li>当前范围内未发现偏差。</li>"}</ul>
<h2>逐镜核对</h2><section><table><thead><tr><th>镜号</th><th>分镜动作</th><th>计划帧位</th><th>机位证据</th><th>素材出处</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></section>
<p>帧位从零开始，包含两端。先核实旧素材与当前分镜的差异，涉及改变已确认设计或补录时先征得用户同意。</p></html>"""


def write(folder,r):
    state=cc.status(r)
    r["status"]=state
    setup.commit(folder/"consistency.json",json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False))
    setup.commit(folder/"consistency.html",page(r))
    print("执行核对",labels[state],folder/"consistency.html",flush=True)
    return state
