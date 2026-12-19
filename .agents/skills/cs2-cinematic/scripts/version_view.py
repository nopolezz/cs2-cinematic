"""Local A/B report. Raw decoder samples, not two finished renders."""
from html import escape
from collections import Counter
import version_score as vs
import storyboard
from cutlist import require

CSS="""*{box-sizing:border-box}body{margin:0 auto;padding:4vw 3vw 9vw;max-width:1260px;background:#0c141d;
color:#e4edf7;font:16px/1.72 system-ui,'Microsoft YaHei',sans-serif}a,strong,header{color:#78e4bf}
a{text-underline-offset:4px}header{letter-spacing:2px;font-size:14px}h1{line-height:1.3;font-size:clamp(26px,4vw,40px)}
p,summary,figcaption{color:#b6c9db}h2{margin:0 0 10px;font-size:23px}section{margin-top:30px;padding:24px;
border:1px solid #2c4054;background:#101d2a;border-radius:14px}b{color:#ffcb8b}
summary{cursor:pointer;padding:9px 0}table{width:100%;border-collapse:collapse;white-space:nowrap}
td,th{padding:9px 12px;text-align:left;border-bottom:1px solid #2a4055}th{background:#1b3040}
.scroll{overflow:auto}.pair{display:grid;grid-template-columns:1fr 1fr;gap:14px}
figure{margin:8px 0}img{display:block;width:100%;height:auto;border-radius:5px}figcaption{font-size:14px}
article{min-width:0;overflow-wrap:anywhere}code{color:#b2cce2}small{color:#a5bed5}
@media(max-width:710px){section{padding:12px}.pair{grid-template-columns:1fr}}"""


def table(head,rows):
    return ('<div class="scroll"><table><tr>'+''.join(f'<th>{v}</th>' for v in head)+'</tr>'+
            ''.join('<tr>'+''.join(f'<td>{escape(str(c))}</td>' for c in row)+'</tr>' for row in rows)+'</table></div>')


def percent(v):
    return "缺少依据" if v is None else f"{v:.2f}%"


def evidence(v,result,letter):
    m=v["qc"].get("measurements",{})
    warnings=[vs.CODES.get(x,x) for x in result["blocked"]]
    issues=Counter(x["code"] for x in v["qc"]["issues"] if x["severity"]!="context")
    why="、".join(warnings) or "未发现硬性冲突"
    notes=" · ".join(result["notes"][:6])
    return f"""<article><strong>{letter}　{escape(v['source'])}</strong><br>
原片帧 {v['first']}–{v['first']+v['count']-1}　{v['fps']} fps　起点 Tick {v['origin']}<br>
<b>{escape(why)}</b><p>{escape(notes)}</p>
<small>亮度中位数 {m.get('luma')}　细节方差中位数 {m.get('sharp')}　面板 {m.get('panel_frames')} 帧　
原声 RMS {m.get('rms_db')} dBFS<br>基础质检提示 {escape('、'.join(issues) or '无')}　版本 {v['id'][:12]}</small></article>"""


def section(number,pair,row):
    a,b=pair["versions"]
    samples=[]
    for left,right in zip(a["images"],b["images"],strict=True):
        require(left["output"]==right["output"],"预览时刻不匹配。")
        markup='<div class="pair">'
        for label,item in zip(("A · 当前","B · 历史"),(left,right)):
            url=escape(item["file"])
            markup+=f"""<figure><a href="{url}"><img loading="lazy" src="{url}" alt="{label}"></a>
            <figcaption>{label}　原片帧 {item['raw']}　对应成片帧 {item['output']}</figcaption></figure>"""
        samples.append(markup+"</div>")
    hero=samples.pop(len(samples)//2)
    risks=table(["异常提示占比","权重","A 当前","B 历史","B − A（百分点）"],
                [[vs.LABEL[k],w,*[percent(x["risk"][k]) for x in row["results"]],
                  f'{row["delta"][k]:+.2f}' if k in row["delta"] else "—"] for k,w in vs.WEIGHTS.items()])
    clock=pair["clock"]
    events=table(["Tick","事件","A 原片帧","B 原片帧","成片帧"],
                 [[e["tick"]," / ".join(e["kinds"]),e["reference"],e["raw"],e["output"]]
                  for e in clock["events"]]) if clock["events"] else "<p>此段没有事件锚点，按连续时间映射。</p>"
    index="不汇总" if row["index"] is None else f'{row["index"]:+.2f} 个百分点'
    facts=''.join(evidence(v,z,k) for v,z,k in zip((a,b),row["results"],"AB",strict=True))
    return f"""<section id="p{number}"><header>第 {pair['index']} 段　/　{pair['shot']}　/　成片帧 {pair['a']}–{pair['b']-1}</header>
    <h2>{escape(pair['purpose'])}</h2><b>{vs.STATUS[row['status']]}</b>　共同权重 {row['common_weight']}/100　加权提示差 {index}
    {hero}<div class="pair">{facts}</div>
    <details><summary>查看其他 {len(samples)} 组同步原片帧</summary>{''.join(samples)}</details>
    {risks}<details><summary>查看 {len(clock['events'])} 个事件时刻与帧号</summary>
    <p>两侧原片采样中心相差最多 {clock['max_center_ms']} ms。B 片首尾取整误差 {clock['edge_ms']} ms。</p>
    {events}</details></section>"""


def page(r,result):
    require(result["versions"]==storyboard.digest(r),"指标结果与原始版本不符。")
    cards=''.join(section(n,p,q) for n,(p,q) in enumerate(zip(r["pairs"],result["rows"],strict=True),1))
    missing=table(["分镜","素材","未比较原因"],[[s["shot"],s["source"],s["reason"]] for s in r["skipped"]]) if r["skipped"] else ""
    inventory=table(["片段","分镜","当前原片","入剪范围（含首尾）","备选数量"],
        [[c["index"],c["shot"],c["source"],f'{c["first"]}–{c["first"]+c["count"]-1}',len(c["alternatives"])] for c in r["inventory"]])
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>R{r['round']:02} · 实录版本对比</title><style>{CSS}</style>
    <header>CS2 CINEMATIC　/　03-3-A · B　/　离线检查</header><h1>第 {r['round']} 回合 · 实录版本对比</h1>
    <strong>{len(r['inventory'])} 段时间线　·　{len(r['pairs'])} 组对比　·　{len(r['skipped'])} 组未完成</strong>
    <p>A 为当前入剪版本，B 为同回合历史备选。截图取自同一成片时间点的原片，点击可放大。未渲染、未改选片。</p>
    <p>表中比例越高，触发技术提示的时间越长。零提示不能证明主体可见、声音同步或镜头更好。
    正差表示 B 的提示更多。缺少证据的项不参与计算，硬性冲突不能抵消。事件窗口取前后各约 80 ms。
    跨镜头衔接和成片听感留待后续复核。</p>
    <a href="versions.json">原始指标与帧映射</a>　<a href="comparison.json">对比结果</a>
    <details><summary>查看全部选片及版本覆盖</summary>{inventory}</details>{missing}{cards}</html>"""
