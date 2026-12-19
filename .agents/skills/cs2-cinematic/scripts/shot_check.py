"""Lightweight selected-shot and cut check. No media writes or game access."""
from pathlib import Path
from html import escape
import argparse
import json
import sys
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parent))
import setup_env as setup
import storyboard
import shot_sanity
from flow_view import CSS

LABEL={"clear":"当前证据未发现明显错误","error":"有明确错误","review":"建议复看","info":"编排提示"}
CAMERA={"archive":"旧库，缺少轨迹","missing":"缺记录","match":"实录符合分镜",
        "different":"实录与新设计不同","error":"实录冲突","unchecked":"时钟异常","unknown":"部分依据缺失"}


def stamp(frame):
    return f"{frame//7200:02}:{(frame//120)%60:02}.{round(frame%120*1000/120):03}"


def page(r):
    flags=[]
    for x in sorted(r["issues"],key=lambda v:("error","review","info").index(v["level"])):
        raw="" if x["raw"] is None else f"　原片帧 {x['raw']}"
        flags.append(f'<p><b>{LABEL[x["level"]]}</b>　{stamp(x["frame"])}　{escape(x["shot"])}{raw}　{escape(x["message"])}</p>')
    seq=[]
    for c in r["segments"]:
        seq.append(f'<tr><td>{c["index"]}</td><td>{escape(c["shot"])}</td><td>{stamp(c["a"]) if "a" in c else "—"}</td>'
                   f'<td>{CAMERA[c["camera"]]}</td><td>{escape(c.get("source","—"))}</td></tr>')
    cuts=[]
    for c in r["cuts"]:
        cuts.append(f'<tr><td>{stamp(c["frame"])}</td><td>{escape(c["left"])} → {escape(c["right"])}</td>'
                    f'<td>{c["gap_ticks"]:+g}</td><td>{c["speed"][0]:.2f}× → {c["speed"][1]:.2f}×</td></tr>')
    sources="已结合原片质检" if r["source_qc"] else "未附原片质检"
    motion="已结合运动复核" if r["motion"] else "未附运动复核"
    preflight='<p><a href="consistency.html">查看同版分镜执行核对 ↗</a></p>' if "preflight" in r else ""
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>R{r['round']:02} · 镜头与衔接</title><style>{CSS}</style><header>CS2 CINEMATIC　/　03-3-C + D　/　第 {r['round']} 回合</header>
    <h1>{LABEL[r['status']]}</h1><strong>{len(seq)} 段　·　{len(cuts)} 个切点　·　{len(r['kills'])} 次击杀</strong>
    <p>{sources}　·　{motion}。时间取自 120 fps 剪辑时间线。机位投影仅作估计。旧库没有实录依据时不能确认主体是否可见。实际观感由用户查看初稿决定。</p>
    {preflight}{''.join(flags)}
    <details><summary>查看全部片段与录制依据</summary><section><table><tr><th>片段</th><th>镜号</th><th>起点</th><th>机位</th><th>原片</th></tr>{''.join(seq)}</table></section></details>
    <details><summary>查看切点，负值表示 Demo 时间回退</summary><section><table><tr><th>时间</th><th>镜头</th><th>间隔 Tick</th><th>速度</th></tr>{''.join(cuts)}</table></section></details>
    <a href="shot-check.json">查看检查记录</a></html>"""


def write(dest,local,plan,board,tl,source=None,review=None,conformance=None):
    read=storyboard.read
    r=shot_sanity.build(plan,board,tl,local,read(source) if source else None,
                         read(review) if review else None,read(review.with_name("motion.json")) if review else None)
    if conformance is not None:
        r["preflight"]=conformance
        if conformance=="error" or (conformance=="review" and r["status"]=="clear"):
            r["status"]=conformance
    setup.commit(dest/"shot-check.json",json.dumps(r,ensure_ascii=False,allow_nan=False,indent=2))
    setup.commit(dest/"shot-check.html",page(r))
    print("镜头与切点",LABEL[r["status"]],dest/"shot-check.html",flush=True)
    return 2 if r["status"]=="error" else 0


def main(argv=None):
    p=argparse.ArgumentParser(allow_abbrev=False,description="仅核对已有镜头与切点")
    p.add_argument("plan",type=Path)
    p.add_argument("--storyboard",type=Path,required=True)
    p.add_argument("--timeline",type=Path,required=True)
    p.add_argument("--source-qc",type=Path)
    p.add_argument("--review",type=Path)
    a=p.parse_args(argv)
    local=setup.owned(setup.ROOT)
    dest=setup.checked(local/"exports")/("shot-check-"+uuid.uuid4().hex[:12])
    dest.mkdir()
    return write(dest,local,storyboard.read(a.plan),storyboard.read(a.storyboard),
                 storyboard.read(a.timeline),a.source_qc,a.review)


if __name__=="__main__":
    try:
        sys.exit(main())
    except (OSError,ValueError,KeyError,IndexError,TypeError,AttributeError,OverflowError) as exc:
        sys.exit("镜头检查未完成。"+str(exc))
