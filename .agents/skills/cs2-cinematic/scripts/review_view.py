"""Offline evidence and action list. Review windows never grant a retake."""
from html import escape
from flow_view import CSS,MASK
from structure_view import LABEL
from local_view import heat

NAMES=dict(priority="优先复看",review="常规复看",uncertain="证据不足",context="背景信息")
REASONS=dict(LABEL)
REASONS.update({"break":"多帧距运动中断","unknown":"追踪依据不足","black_patch":"突然出现深色块",
    "local_jump":"局部结构突变","moving_edge":"边缘区域持续移动","parallax":"可能存在前后景视差",
    "sweep":"区域连续移动","turn":"快速转身仍有连续支持","local_change":"有明显局部变化",
    "hud":"可能是击杀栏","weapon":"可能是手臂或枪械","flash":"局部亮度脉冲或暖色变化",
    "actor":"与人物投影重叠","minor":"小范围变化","exposure":"整体亮度偏移可解释",
    "corroborated":"同时间另有机位或遮挡线索","inside_proxy":"相机进入人体估计范围",
    "near_clip":"估算近裁面相交","below":"低于导航面","grazing":"极近地面","close":"贴近地面",
    "margin":"接近人物","held":"沿用端点机位","outside_track":"超出人物轨迹",
    "incomplete":"几何采样不全","local_candidate":"人物局部可能受遮挡","small":"主体偏小",
    "action_candidate":"动作遮挡候选","entry_candidate":"入场遮挡候选",
    "environment_candidate":"环境遮挡候选","regional_change":"人物区域变化"})


def explain(codes):
    return "、".join(escape(REASONS.get(k,k)) for k in codes)


def interval(e):
    return str(e["start"]) if e["start"]==e["last"] else f'{e["start"]}–{e["last"]}'


def page(r,summary):
    table=[]
    windows=[]
    logs=[]
    for src,c in zip(r["clips"],summary["clips"],strict=True):
        i=c["index"]
        name=f'{i:02} · {escape(str(c["shot"]))}'
        counts=c["counts"]
        table.append(f'<tr><td><a href="#s{i}">{name}</a></td><td>{MASK[c["mask"]]}</td><td>{c["candidates"]}</td>'
                     f'<td>{len(c["queue"])}</td><td>{counts.get("uncertain",0)}</td><td>{counts.get("context",0)}</td></tr>')
        rows={q["raw"]:q for q in src["local"]["rows"]}
        for win in c["queue"]:
            level=win["level"]
            items=[c["events"][j] for j in win["events"]]
            peak=max((e for e in items if e["kind"]=="local" and "peak" in e),key=lambda e:e["area"],default=None)
            pic=""
            if peak:
                row=rows[peak["peak"]]
                detail="" if peak["retention"] is None else f'　全局追踪保留 {peak["retention"]:.1%}'
                pic=heat(row)+f'<p>原片第 {peak["peak"]} 帧　选中区域 {peak["area"]:.1%}　外接框 {peak["box"]}{detail}</p>'
            for e in items:
                if "edge_black" in e["reasons"]:
                    pic+=f'<p>边缘持续黑块 · 原片帧 {interval(e)}，第 {e["peak"]} 帧最大覆盖 {e["area"]:.1%}，外接框 {e["box"]}（480 × 270）。请确认是否有建筑截面遮挡。</p>'
            a=max(c["first"],win["start"]-round(c["fps"]*.15))
            b=min(c["first"]+c["count"]-1,win["last"]+round(c["fps"]*.15))
            block=f"""<details><summary><b>{NAMES[level]}</b>　{name}　原片帧 {interval(win)}　{explain(win['reasons'])}</summary>
<p>来源 {escape(str(c['source']))}　·　{c['fps']} fps<br>建议看第 {a}–{b} 帧，约 {a/c['fps']:.3f}–{(b+1)/c['fps']:.3f} 秒。</p>{pic}</details>"""
            windows.append((level,block))
        log="".join(f'<tr><td>{interval(e)}</td><td>{NAMES[e["level"]]}</td><td>{explain(e["reasons"])}</td></tr>' for e in c["events"])
        logs.append(f'<details id="s{i}"><summary>{name}　·　{len(c["events"])} 条事件</summary>'
                    f'<section><table><tr><th>原片帧</th><th>分级</th><th>依据</th></tr>{log}</table></section></details>')
    n=summary["windows"]
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>R{r['round']:02} · 视觉复核</title><style>{CSS}details:target{{outline:2px solid #78ddbf}}svg{{width:100%}}</style><body>
<header>CS2 CINEMATIC　/　视觉复核　<a href="review.json">事件数据</a>　<a href="motion.html">逐帧依据</a></header>
<h1>第 {r['round']} 回合 · {len(windows)} 段建议回看</h1>
<p>优先 {n.get('priority',0)} 段　常规 {n.get('review',0)} 段　另有 {summary['counts'].get('uncertain',0)} 条证据不足。几何报告{'已接入' if summary['geometry'] else '未接入'}，遮挡报告{'已接入' if summary['occlusion'] else '未接入'}。</p>
<p>原片从 0 计帧。各段独立分析，聚合范围仅表示变化发生的窗口。高亮轮廓显示局部变化，黑色表示无法比较。优先复看不等于穿模，不会自动补录。</p>
{''.join(block for _,block in sorted(windows,key=lambda pair:pair[0])) or '<p>未触发优先或常规复看，请同时核对证据缺口。</p>'}
<h2>片段与证据缺口</h2><p>旧片缺少实录投影时只分析画面。投影为估计值。背景信息保留在下方明细中。</p>
<section><table><tr><th>片段</th><th>依据</th><th>局部变化次数</th><th>复看窗口</th><th>证据不足</th><th>背景信息</th></tr>
{''.join(table)}</table></section><h2>完整事件</h2>{''.join(logs)}</body></html>"""
