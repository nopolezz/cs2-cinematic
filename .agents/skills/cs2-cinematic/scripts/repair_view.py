"""Self-contained repair plan; no launch controls."""
from html import escape
import json
from flow_view import CSS,MASK
from repair_policy import LABEL

STATUS={"preview":"有预检候选","locked":"无可调机位","blocked":"暂不推荐"}
FIELDS={"height":"高度","distance":"距离","fov":"视场角"}


def show(z):
    return escape(json.dumps(z,ensure_ascii=False,separators=(", ",": ")))


def candidates(k,entry):
    head=escape(k.split("-")[0])+" · "+escape(entry["issue"])+"　"+STATUS[entry["status"]]
    if "baseline" not in entry:
        return f'<details><summary>{head}</summary>保留现有机位与显式参数。</details>'
    base=entry["baseline"]
    same={None:"缺少实录依据",False:"实录与设计不同",True:"实录与设计相同"}[base["same_recorded"]]
    lines=[]
    for q in entry["candidates"]:
        fields="、".join(FIELDS[k]+f'{v:+}' for k,v in q["delta"].items())
        status="拦截" if q["blocked"] else "优先预览" if q["keys_digest"]==entry["selected"] else "备选"
        m=q["metrics"]
        info="、".join(q["blocked"]+q["notes"]) or "未见明显几何冲突"
        lines.append(f'<tr><td>{status}</td><td>{fields}</td><td>{m["event_edge"]:.2f}</td>'
                     f'<td>{m["samples"]}</td><td>{escape(info)}</td></tr>')
    return f"""<details><summary>{head}　·　{same}</summary>
<p>对照基准为终版分镜设计。{escape(base['params']['label'])}，{escape(base['params']['side'])}，
高度 {show(base['params']['height'])}，距离 {show(base['params']['distance'])}，视场角 {show(base['params']['fov'])}。</p>
<section><table><tr><th>状态</th><th>相对设计的变化</th><th>事件偏离</th><th>路径测点</th><th>备注</th></tr>
{''.join(lines)}</table></section></details>"""


def page(r):
    rows=[]
    details=[]
    for c in r["clips"]:
        name=f'{c["index"]:02} · {escape(c["shot"])}'
        labels="、".join(dict.fromkeys(LABEL[t["action"]] for t in c["tasks"]))
        rows.append(f'<tr><td><a href="#c{c["index"]}">{name}</a></td><td>L{c["level"]}</td><td>{labels}</td>'
                    f'<td>{MASK[c["mask"]]}</td><td>{escape(c["purpose"])}</td></tr>')
        parts=[]
        for t in c["tasks"]:
            note=t.get("observation")
            span=t.get("window")
            line=f'<p><b>L{t["level"]} · {LABEL[t["action"]]}</b>　{escape(t["why"])}'
            if note:
                line+=f'<br>原片 {note["first"]}–{note["last"]} 帧　{escape(note["evidence"])}'
            if span:
                line+=f'<br>原片 {span["start"]}–{span["last"]} 帧'
            if "gaps" in t:
                line+="<br>证据不足的帧段　"+"、".join(f'{z["start"]}–{z["last"]}' for z in t["gaps"])
            if "proposal" in t:
                line+='<br><code>'+show(t["proposal"])+'</code>'
            parts.append(line+'</p>')
            if "ref" in t:
                parts.append(candidates(t["ref"],r["library"][t["ref"]]))
        if "survey" in c:
            parts.append('<small>以下是预检演练，不代表需要补录。</small>'+candidates(c["survey"],r["library"][c["survey"]]))
        locks=escape("、".join(c["locks"]) or "按分镜约束执行")
        details.append(f'<details id="c{c["index"]}"><summary>{name}　·　{labels}</summary>'
                       f'<p>{escape(c["source"])}　{c["first"]}–{c["first"]+c["count"]-1} 帧 · {c["fps"]} fps<br>保留要求　{locks}</p>'
                       +''.join(parts)+'</details>')
    counts="　".join(f'L{i} · {r["levels"].get(str(i),0)} 段' for i in range(4))
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>第 {r['round']} 回合 · 修正预案</title><style>{CSS}details:target{{outline:2px solid #83debc}}code{{overflow-wrap:anywhere}}</style>
<body><header>03-1 / 03-2　<a href="repair.json">参数与轨迹</a></header><h1>第 {r['round']} 回合 · 离线修正预案</h1>
<strong>{counts}</strong><p>按每个片段的最高等级计数。L0 保留，L1 后期微调，L2 进一步复核或受限修正，L3 已指出原片故障。没有触发补录或修改素材。</p>
<p>{escape(r['navigation'])}。事件偏离为目标到画面中心的归一化距离，达到 1 可能出画。导航面不包含完整的墙体和箱体，候选仍需核对画面。</p>
<section><table><tr><th>镜头</th><th>等级</th><th>处理建议</th><th>证据</th><th>创意</th></tr>{''.join(rows)}</table></section>
<h2>分段依据与候选</h2>{''.join(details)}</body></html>"""
