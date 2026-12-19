"""Local review page for temporal evidence. Source frame numbers, not edit time."""
from html import escape
from collections import Counter
from structure_view import cues,LABEL
import local_view

NAMES=dict(start="首帧",continuous="连续",complex="复杂运动",unknown="证据不足",**{"break":"疑似断裂"})
MASK=dict(pov="枪械区域估计",recorded="实录投影",archive="旧片 · 无投影",missing="无实录机位")
CSS="""body{margin:4% auto;width:min(95%,1100px);background:#101a24;color:#e9f1f8;font:16px/1.7 system-ui}
header,a,strong,h1{color:#7fe5bc}p,small{color:#b0c5d8}section{overflow:auto}
table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{padding:9px;text-align:left;border-bottom:1px solid #314254}
th,details{background:#192a39}details{margin:12px 0;padding:12px}summary{cursor:pointer}b{color:#ffd08f}"""


def page(r):
    table=[]
    reviews=[]
    for c in r["clips"]:
        m=c["motion"]
        states=Counter(m["states"])
        title=f'{c["index"]:02} · {escape(str(c["shot"]))}'
        flagged={}
        for raw,stage,codes,_ in cues(c):
            flagged.setdefault(raw,[]).append(stage+" "+"、".join(LABEL[k] for k in codes))
        rows={q["raw"]:q for q in m["rows"]}
        selected=set(flagged)|{n for n,q in rows.items() if q["state"] in ("break","unknown")}
        if selected:
            review=[]
            for n in sorted(selected):
                row=rows.get(n,dict(pairs=[]))
                p=next(iter(row["pairs"]),{})
                dx=p.get("dx","—")
                drift=next((e["drift_px"] for e in row["pairs"] if "drift_px" in e),"—")
                text=NAMES.get(row.get("state"),"未采样")
                review.append(f'<tr><td>{n}</td><td>{" ".join(flagged.get(n,[]))}</td><td>{text}</td>'
                              f'<td>{p.get("gap","—")}</td><td>{p.get("inliers","—")}</td><td>{dx}</td><td>{drift}</td></tr>')
            reviews.append(f'<details><summary>{title}　{len(review)} 个复核位置</summary><p>{escape(str(c["source"]))}</p>'
                           '<section><table><tr><th>原片帧</th><th>结构提示</th><th>运动</th><th>最短帧距</th>'
                           '<th>内点</th><th>水平位移</th><th>首个可比误差</th></tr>'+''.join(review)+'</table></section></details>')
        table.append(f'<tr><td>{title}</td><td>{c["first"]}–{c["first"]+c["count"]-1}</td>'
                     f'<td>{MASK[c["mask_mode"]]}</td><td>{states["continuous"]}</td><td>{states["complex"]}</td>'
                     f'<td>{states["unknown"]}</td><td>{states["break"]}</td></tr>')
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>运动连续性 · R{r['round']:02}</title><style>{CSS}</style><body><header>02-B2-C3　<a href="review.html">事件复核</a>　<a href="motion.json">原始数据</a></header>
<h1>第 {r['round']} 回合 · 运动连续性</h1><p>{r['sources']} 条原片 · {len(table)} 个片段 · {r['scanned']:,} 帧次。按运动采样位置计数，片段首帧不参加比较。
复杂运动包含快速甩镜和长间隔匹配困难。缺少投影的素材依靠背景分布估计，不能排除人物干扰。</p>
<section><table><tr><th>片段 · 镜头</th><th>原片帧号</th><th>遮罩依据</th><th>连续</th><th>复杂</th><th>不足</th><th>疑似断裂</th></tr>
{''.join(table)}</table></section><h2>结构提示与运动复核</h2>
<p>原片从第 0 帧起。位移为最短间隔画面中心的水平变化，误差为短间隔累计运动与直接估计的中位距离，单位均为 480 × 270 分析像素。破折号表示无可用证据。运动断裂无法单独证明穿模。</p>
{''.join(reviews) or '没有需要单独复核的采样位置。'}{local_view.section(r["clips"])}</body></html>"""
