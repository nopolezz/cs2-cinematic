"""Concise local proof with silent full-resolution clips."""
from html import escape
from version_view import CSS,table

STATUS={"blocked":"已拦截 · 仅诊断","review":"保留原片 · 待复核","trial":"局部检查通过 · 待验收"}


def page(r):
    cards=[]
    for p in r["pairs"]:
        area=p["area"]
        status=STATUS[p["status"]] if r["preview"] or p["status"]!="trial" else "时间线通过 · 未试渲染"
        section=f"""<section><header>{escape(p['shot'])}　/　第 {p['index']} 段　/　{status}</header>
        <h2>成片帧 {area['start']} – {area['end']-1}　·　{area['frames']/120:.2f} 秒</h2>
        <p>{escape(p['why'])}　快门 {p['shutter']}°　
        变速曲线{'局部重算后有变化' if p['speed_changed'] else '一致'}　
        原声保护区{'变化，需复核' if p['guards_changed'] else '一致'}</p>"""
        if r["preview"]:
            rows=[]
            section+='<div class="pair">'
            for key,label in [("a","A　当前选片"),("b","B　历史备选")]:
                data=p[key]
                path=p["folder"]+"/"+key.upper()
                section+=f'<figure><video controls muted playsinline preload="none" poster="{path}.jpg" src="{path}.mp4"></video><figcaption><a href="{path}.mp4">{label} ↗</a></figcaption></figure>'
                z=data["measurements"]
                n=data["counts"]
                rows.append([label,n["finished"],str(n["effective"])+" / "+str(n["motion"]),
                             z["luma"],z["chroma"],z["sharp"],len(data["checks"])])
            section+='</div>'+table(["版本","精修帧","测到变化 / 方向模糊帧","亮度","色度","中心细节方差","对照帧"],rows)
            if p["warnings"]:
                section+='<p><b>复查提示</b>　'+escape("　".join(p["warnings"]))+'</p>'
        section+='<p>'+escape('　'.join(p["notes"]))+'</p>'
        cards.append(section+"</section>")
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>第 {r['round']} 回合 · 替换试验</title><style>{CSS}video{{width:100%;border-radius:6px}}</style>
    <header>CS2 CINEMATIC　/　03-3-E4-A + B　/　离线检查</header><h1>第 {r['round']} 回合 · {len(cards)} 组{'无声局部试片' if r['preview'] else '时间线预检'}</h1>
    <p>每次只替换一个片段，固定其他镜头、总帧数、击杀位置及卡面。没有更改正式选片。画质指标仅用于定位异常，不能直接判断优劣。正式验收还需核对声音和全片。</p>
    <p>方向模糊按窗口内实际传入非零方向参数的精修帧统计。比较同帧打开和关闭该效果时的抽样亮度。0 / 0 表示该段不需要额外方向模糊，快门积分仍正常执行。</p>
    <a href="quality.json">查看逐项结果</a>　<a href="baseline.json">基准时间线</a>{''.join(cards)}</html>"""
