"""Standalone offline D1/D2 inspection view."""
from html import escape

LABEL = dict(black="近黑",edge_black="边缘持续黑块",white="近白",uniform="大面积纯色",collapse="画面细节骤减",
             jump="大范围突变",patch="局部色块",feature_loss="特征点骤减",
             texture_loss="纹理减弱",expansion="快速放大",repeated_texture="重复纹理增强")


def cues(c):
    for w in c["d1"].get("edge_black",[]):
        yield w["peak"],"D1",["edge_black"],(f'原片帧 {w["start"]}–{w["last"]} · 最大覆盖 {w["area"]:.1%}'
            f' · 外接框 {w["box"]}（480 × 270），请确认是否有建筑截面遮挡')
    for f in c["d1"]["flags"]:
        yield f["raw"],"D1",f["codes"],"格号 "+", ".join(map(str,f["tiles"]))
    for s in c["d2"]["samples"]:
        if s["signals"]:
            fit = s.get("plane",{})
            detail = f'特征点 {s["points"]} · 重复度 {s["repetition"]:.2f}'
            if "scale" in fit:
                detail += f' · 局部倍率 {fit["scale"]:.3f}'
            yield s["raw"],"D2",s["signals"],detail


def page(r):
    rows,notes = [],[]
    for c in r["clips"]:
        items = sorted(cues(c))
        d = c["d2"]
        who = "第一人称" if c["kind"]=="pov" else "第三人称"
        title = f'{c["index"]:02} · {escape(str(c["shot"]))} · {who}'
        n = len({x[0] for x in items})
        link = f'<a href="#s{c["index"]}">{n} 帧待看</a>' if n else "—"
        rows.append(f'<tr><td>{title}</td><td>{c["first"]}–{c["first"]+c["count"]-1} · {c["fps"]} fps</td>'
                    f'<td>{c["count"]}</td><td>{d["count"]}</td>'
                    f'<td>{d["planes"].get("supported",0)} / {sum(d["planes"].values())}</td><td>{link}</td></tr>')
        if items:
            notes.append(f'<section id="s{c["index"]}"><h3>{title}</h3><p>来源 {escape(str(c["source"]))}</p>')
            for raw,stage,codes,detail in items:
                label = "、".join(LABEL[k] for k in codes)
                notes.append(f'<p><strong>原片第 {raw} 帧 · {raw/c["fps"]:.4f} 秒 · {stage} {label}</strong><br>{detail}</p>')
            notes.append('</section>')
    count = sum(c["d2"]["count"] for c in r["clips"])
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>R{r['round']:02} · 画面结构检查</title>
<style>body{{background:#101a24;color:#ebf3fa;font:16px/1.65 system-ui;margin:4% auto;width:min(95%,1060px)}}
a,strong,h1{{color:#75e2bc}}p{{color:#b3c6d6;overflow-wrap:anywhere}}div{{overflow:auto}}
table{{width:100%;border-collapse:collapse;white-space:nowrap}}th,td{{text-align:left;padding:9px;border-bottom:1px solid #324456}}
th,section{{background:#182838}}section{{padding:4px 20px;margin:16px 0}}</style>
<body><header>02-B2-C3 · D1 / D2　　<a href="structure.json">原始数据</a></header>
<h1>第 {r['round']} 回合 · 画面结构检查</h1>
<p>{r['sources']} 条原片　{len(rows)} 段入剪区间　{r['decoded']:,} 帧去重　D1 检查 {r['scanned']:,} 帧次　D2 采样 {count:,} 帧次</p>
<p>按原片编号，从 0 起，区间含首尾。重用的画面按片段独立检查。平面支持列显示符合拟合条件的帧对数与全部比较数，首帧无参照。
快速转身、闪光和变焦也可能触发提示。仅供复核，无法据此认定穿模或排除风险。</p>
<div><table><thead><tr><th>片段 · 镜头</th><th>原片范围</th><th>D1</th><th>D2</th><th>平面支持</th><th>提示</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div><h2>复核位置</h2>
<p>格号按 8 列 × 5 行排列，从左上角 0 到右下角 39。秒数相对于对应原片开头。</p>
{''.join(notes) or '<p>本次未触发结构提示。</p>'}</body></html>"""
