"""Self-contained D3-C report. No source frames embedded."""
from collections import Counter
from html import escape


def heat(row,truth=None):
    # SVG uses the same pixel coordinate system and half-open boxes as OpenCV.
    palette=["#172532","#265975","#2b908c","#f2c464","#f28a4a","#ef544c"]
    invalid=set(row["invalid"])
    paths={colour:[] for colour in palette+["#090e14"]}
    regions={j for z in row['regions'] for j in z['cells']}
    for i,value in enumerate(row['heat']):
        colour="#090e14" if i in invalid else palette[min(5,value//35)]
        paths[colour].append(f'M{i%32*15} {i//32*15}h15v15h-15z')
    svg=['<svg xmlns="http://www.w3.org/2000/svg" style="width:100%;max-width:600px" viewBox="0 0 480 270" role="img" aria-label="热色表示残差较高，白框为估计，黑色区域无法比较">']
    for colour,parts in paths.items():
        if parts:
            svg.append(f'<path fill="{colour}" d="{"".join(parts)}"/>')
    # Boundaries of the actual selected cells, distinct from the coarse boxes.
    segments=[]
    for i in sorted(regions):
        x,y=i%32*15,i//32*15
        if not x or i-1 not in regions:
            segments.append(f'M{x} {y}v15')
        if x==465 or i+1 not in regions:
            segments.append(f'M{x+15} {y}v15')
        if i-32 not in regions:
            segments.append(f'M{x} {y}h15')
        if i+32 not in regions:
            segments.append(f'M{x} {y+15}h15')
    svg.append(f'<path stroke="#bef1ff" fill="none" d="{"".join(segments)}"/>')
    for z in row["regions"]:
        x,y,u,v=z["box"]
        svg.append(f'<rect x="{x+1}" y="{y+1}" width="{u-x-2}" height="{v-y-2}" stroke="white" stroke-width="2" fill="none"/>')
    if truth:
        x,y,u,v=truth
        svg.append(f'<rect x="{x+2}" y="{y+2}" width="{u-x-4}" height="{v-y-4}" fill="none" stroke="#66ffa3" stroke-width="3" stroke-dasharray="7 4"/>')
    return "".join(svg)+"</svg>"


def section(clips):
    if not all("local" in c for c in clips):
        return ""
    counts=Counter()
    details=[]
    for c in clips:
        counts.update(c["local"]["counts"])
        rows=c["local"]["rows"]
        flagged=[r for r in rows if r["state"]=="candidate"]
        unknown=[r["raw"] for r in rows if r["state"]=="unknown"]
        if not flagged and not unknown:
            continue
        title=f'{c["index"]:02} · {escape(str(c["shot"]))}'
        details.append(f'<details><summary>{title}　{len(flagged)} 次局部变化　{len(unknown)} 次无法补偿</summary>')
        if unknown:
            details.append('<p>无法补偿的原片帧号　'+', '.join(map(str,unknown[:25]))+(' …' if len(unknown)>25 else '')+'</p>')
        if flagged:
            biggest=max(flagged,key=lambda r:r["regions"][0]["area"])
            details.append(f'<p>最大连通区域所在帧　{biggest["raw"]}　·　有效画面 {biggest["valid"]:.1%}</p>'+heat(biggest))
            details.append('<section><table><tr><th>原片帧</th><th>帧距</th><th>最大区域坐标</th><th>区域数</th><th>最大面积</th><th>未支持背景模型</th><th>接边</th><th>与投影框相交</th></tr>')
            for row in flagged:
                z=row["regions"][0]
                loss="—" if z["loss"] is None else f'{z["loss"]:.0%}'
                target=("是" if z["projected_overlap"] else "否") if c.get("mask_mode")=="recorded" and c["motion"].get("masked")==c["count"] else ("是" if z["projected_overlap"] else "未知")
                details.append(f'<tr><td>{row["raw"]}</td><td>{row["gap"]}</td><td>{z["box"]}</td><td>{len(row["regions"])}</td>'
                               f'<td>{z["area"]:.1%}</td><td>{loss}</td><td>{"是" if z["border"] else "否"}</td><td>{target}</td></tr>')
            details.append('</table></section>')
        details.append('</details>')
    return f"""<h2>运动补偿与局部变化 · C1–C3</h2>
<p>{sum(counts.values()):,} 次比较中，{counts['candidate']:,} 次出现局部变化，{counts['unknown']:,} 次无法可靠补偿。
前景、人物、枪火等都可能触发。每行表示与较早原片帧的差异，不能据此确定异常持续时间。</p>
<p>按片段显示最大区域所在帧。暖色表示亮度或颜色与结构的联合残差较高，黑色表示有效面积不足。浅蓝轮廓为选中网格，白框为外接框。坐标使用 480 × 270 分析图，右下角不包含在框内。</p>
{''.join(details)}"""
