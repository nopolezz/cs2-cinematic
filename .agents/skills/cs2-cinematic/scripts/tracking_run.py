"""Launch the optional tracker outside the editing interpreter."""
from pathlib import Path
import json
import subprocess as sp

import setup_env as setup


def interpreter(local):
    exe = local
    for part in ("envs","tracking-v1","Scripts","python.exe"):
        exe = setup.checked(exe/part)
    if not exe.is_file():
        raise ValueError("缺少 tracking-v1 独立环境，见 references/tracking.md。")
    return exe


def inspect(local, projection, board=None):
    if board is not None:
        import subject_policy
        projection = dict(projection, subject_policies=subject_policy.profiles(board,projection))
    result = sp.run([interpreter(local), "-I", "-B", "-X", "utf8", Path(__file__).with_name("tracking_worker.py")],
                    input=json.dumps(projection, allow_nan=False, separators=(",",":")),
                    capture_output=True, encoding="utf8", errors="replace", timeout=1200)
    if result.returncode:
        raise ValueError("独立追踪失败，投影仍可用。"+result.stderr[-480:])
    report = json.loads(result.stdout)
    evidence = report.pop("occlusion") if board is not None else None
    return report,evidence


def run(local, dest, projection, board=None):
    from projection_run import save_json
    report,evidence=inspect(local,projection,board)
    save_json(dest/"tracking.json", report)
    setup.commit(dest/"tracking.html", page(projection, report))
    print("主体追踪",dest/"tracking.html",flush=True)
    return evidence


def page(projection, report):
    from collections import Counter
    from html import escape
    labels = {"tracked":"连续追踪", "located":"单帧定位", "uncertain":"证据不足",
              "interpolated":"短段插值", "unsampled":"未推算", "excluded":"无可用投影"}
    totals = Counter()
    cards = []
    for s, t in zip(projection["segments"], report["segments"], strict=True):
        if "rows" not in t:
            continue
        counts = t["counts"]
        totals.update(counts)
        title = escape(f'{s["shot"]} · {s["kind"]}')
        pictures = []
        for sample in s["samples"]:
            f = s["frames"][sample["local"]]
            row = t["rows"][f["raw"]-s["first"]]
            shapes = ""
            if "prior" in row:
                x,y = row["prior"]
                shapes += f'<path d="M{x-19} {y}h38 M{x} {y-19}v38" stroke="#ffc455" stroke-width="6"/>'
            if "head" in row:
                x,y = row["head"]
                radius = row["radius"]
                shapes += (f'<ellipse cx="{x}" cy="{y}" rx="{radius}" ry="{radius*1.18:.1f}" '
                           'stroke="#59ffe0" stroke-width="5" fill="none"/>'
                           f'<circle cx="{x}" cy="{y}" r="6" fill="#59ffe0"/>')
            pictures.append(f'<figure><div><img loading="lazy" alt="原片" src="{escape(sample["file"])}">'
                            f'<svg viewBox="0 0 1920 1080">{shapes}</svg></div>'
                            f'<figcaption>原片 {f["raw"]}　成片 {f["frame"]}　{labels[row["state"]]}</figcaption></figure>')
        summary = "　".join(f"{v} {counts[k]}" for k,v in labels.items() if counts.get(k))
        cards.append(f'<section><h2>{title}</h2><p>{s["fps"]} fps　{summary}</p><article>{"".join(pictures)}</article></section>')
    skipped = len(report["segments"])-len(cards)
    return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>原片主体追踪</title>
<style>
body{background:#10151b;color:#f2f5f8;font:15px/1.7 system-ui,sans-serif;max-width:1440px;margin:auto;padding:3vw}
article{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:14px}
figure{margin:0}div{position:relative}img,svg{display:block;width:100%}svg{position:absolute;inset:0}
section{border-top:1px solid #36414c;margin:30px 0}a,em{color:#59ffe0;font-style:normal}b{color:#ffc455}
p,figcaption{color:#c1ced9}figcaption{padding-top:6px}input:not(:checked)~section svg{display:none}
</style>""" + f"""
<h1>第 {report['round']} 回合 · 原片主体追踪</h1>
<p>{len(cards)} 段实录第三人称，跳过 {skipped} 段。连续追踪 {totals['tracked']} 帧，单帧定位 {totals['located']} 帧，短段插值 {totals['interpolated']} 帧。</p>
<p><b>橙色十字</b> 为三维投影，<em>青色椭圆</em> 为头部候选区域。只追踪分镜指定主体，未验证身份、全身边界或遮挡。插值没有独立画面证据。</p>
<p><a href="projection.html">原片时间映射</a>　<a href="tracking.json">逐帧数据</a></p>
<input id="overlay" type="checkbox" checked><label for="overlay">显示定位标记</label>
{''.join(cards)}</html>"""
