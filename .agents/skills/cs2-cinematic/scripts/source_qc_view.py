"""Small standalone source QC report. No embedded footage or absolute media paths."""
from html import escape
import json

import setup_env as setup

LABEL={"pass":"未见异常","review":"需复查","error":"存在异常","context":"提示"}
CODES={"black":"近黑屏","white":"近白屏","under":"持续偏暗","over":"持续偏亮","soft":"中心细节偏低","hiss":"持续高频异常",
       "freeze":"连续重复画面","hold":"低运动片段","jump":"画面突变","panel":"疑似绿色进度面板","hud":"疑似固定深色文字栏",
       "pts":"时间戳断点","origin":"轨道原点偏移","silent":"近静音","empty":"原声全静音",
       "short":"原声末尾不足","length":"原声音画时长异常","missing_audio":"本段无对应原声",
       "click":"瞬时幅度跳变","clip":"疑似削波","decode":"读取或解码失败"}


def flags(item):
    notes=[]
    for x in item["issues"]:
        text=f'{LABEL[x["severity"]]} · {CODES[x["code"]]} {x["start"]}–{x["end"]-1}'
        notes.append(f'<div class="{x["severity"]}">{text}</div>')
    return "".join(notes) or '<span class="pass">未见异常</span>'


def table(rows):
    return '<section><table>'+''.join('<tr>'+''.join(f'<td>{x}</td>' for x in row)+'</tr>' for row in rows)+'</table></section>'


def page(r):
    rows=[["序号","镜号","源","原片帧位","亮度","色度","细节","峰值 dBFS","入剪核对"]]
    sources=[["源","文件夹","用途","帧率","帧数","声画差 ms","全文件扫描"]]
    for c in r["clips"]:
        m=c.get("measurements",{})
        rows.append([c["index"],escape(c["shot"]),c["source"],f'{c["start"]}–{c["end"]-1}',
                     *(m.get(k,"–") for k in ("luma","chroma","sharp","peak_db")),flags(c)])
    for s in r["sources"]:
        sources.append([s["id"],escape(s["name"]),"入剪来源" if s["selected"] else "历史备选",
                        s.get("fps","–"),s.get("frames","–"),s.get("delta_ms","–"),
                        escape(s["error"]) if "error" in s else flags(s["full"])])
    looks=[["人称","段数","亮度","色度","中心细节","水平梯度"]]
    for group,m in r["look"]["groups"].items():
        looks.append(["第一人称" if group=="pov" else "第三人称",
                      *(m[k] if m[k] is not None else "–" for k in ("count","luma","chroma","sharp","gradient"))])
    selected=sum(s["selected"] for s in r["sources"])
    compare="、".join(r["look"]["review"]) or "未超过粗筛阈值"
    counts="　".join(f'{LABEL[level]} {sum(c["status"]==level for c in r["clips"])}' for level in ("pass","review","error"))
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>R{r["round"]:02} · 原片质量检测</title><style>
body{{font:15px/1.7 "Microsoft YaHei UI",sans-serif;background:#101621;color:#e9f1ff;margin:auto;max-width:1100px;padding:4%}}
p,small{{color:#b3c1d8}}section{{overflow:auto;background:#192435;border-radius:12px;padding:12px}}
table{{font-variant-numeric:tabular-nums;border-collapse:collapse;width:100%;font-size:14px;white-space:nowrap}}
td{{padding:8px;border-bottom:1px solid #304157}}tr:first-child,.context{{color:#aebcd3}}
.pass,a{{color:#79e7c6}}.review{{color:#ffcf79}}.error{{color:#ff968b}}</style>
<small>CS2 CINEMATIC　/　02-A　/　R{r['round']:02}</small>
<h1>入剪素材　<span class="{r['status']}">{LABEL[r['status']]}</span></h1>
<p>共 {len(r['clips'])} 段，来自 {selected} 份原片。另有 {len(r['sources'])-selected} 份历史备选。{counts}</p>
<p>源编号对应下方全文件表。帧号从零开始，含首尾。历史备选、未用区间及提示不单独影响入剪结论。</p>
<a href="source-qc.json">完整数值与检测记录 ↗</a>
<h2>逐段检测</h2>{table(rows)}
<h2>不同人称的原片对照</h2>{table(looks)}
<p>跨人称提示　{compare}。按片段取中位数，排除闪光特写和受闪镜头。亮度、色度、中心细节分别采用缩小画面的 Y 值、色度幅度和拉普拉斯方差。场景、景别和纹理也会改变这些数值。</p>
<h2>全文件扫描</h2>{table(sources)}
<p>时间差为 WAV 减视频的总时长。原片内部可能包含多个机位和预留帧。全文件中的切换需要结合实际入剪区间判断。基础检测无法证明人物完整入画、没有穿模、每声枪响对齐或成片主观质量合格。</p></html>"""


def write(dest,r):
    setup.commit(dest/"source-qc.json",json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False))
    setup.commit(dest/"source-qc.html",page(r))
    print("原片质检",LABEL[r["status"]],dest/"source-qc.html",flush=True)
