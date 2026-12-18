"""Self-contained local reports. Only generated relative asset names."""
from html import escape as e
from urllib.parse import quote
from style_profile import read,TOPICS

LABEL=dict(zip(TOPICS,["叙事","运镜","节奏","画面","选手卡面","信息动画","转场"]))
CSS="""body{background:#0c1219;color:#e7edea;font:16px/1.7 'Microsoft YaHei',system-ui;margin:auto;max-width:1140px;padding:4vw}
small,b,a{color:#7de7c7}a{text-underline-offset:.3em}h1{font-size:clamp(26px,4vw,48px);line-height:1.2;margin:15px 0}
h2{margin-top:36px}p{color:#b5c5ce}section,details{background:#131f2a;padding:16px 22px;margin:14px 0;border-radius:12px}
img,video{display:block;width:100%;margin:14px auto;background:#06090c;border-radius:6px}summary{cursor:pointer}span{color:#efc694}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(390px,100%),1fr));gap:14px}.grid section{margin:0}
strong{font-size:1.2em}nav{padding-top:22px}a{overflow-wrap:anywhere}"""
def clock(s):
    m,sec=divmod(round(s*1000),60000)
    return "%02d:%06.3f"%(m,sec/1000)
def page(dest,title,body):
    (dest/'index.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"><title>'+e(title)+'</title><style>'+CSS+
        '</style><body><small>CS2 CINEMATIC　 /　 STYLE LAB　　　个人风格库　·　仅本地</small><h1>'+e(title)+'</h1>'+
        body+'</body></html>',encoding="utf8")
def item(dest):
    scan=(dest/"scan.json").exists()
    d=read(dest/("scan.json" if scan else "detail.json"))
    s=d["source"]
    out=f'<p>{e(s["name"])}　·　{s["width"]} × {s["height"]}　·　约 {s["fps"]} fps　·　{clock(d["start"])} → {clock(d["end"])}</p>'
    if scan:
        out+=f'<section><strong>{d["samples"]:,} 个采样帧　 /　 {len(d["cuts"])} 个切点候选　 /　 {len(d["ribbons"])} 段卡面候选</strong>'
        out+=f'<p>每秒 {d["rate"]} 帧。快速甩枪、闪白可误判，卡面可漏检或重复。以下均为取证窗口，不等于独立回合。</p>'
        out+='<p>暗部 / 中值 / 亮部 / RGB 通道极差　'+"　".join(map(str,d['median']))+'　（各帧统计的中位数，0–255）</p></section>'
        for prefix,label in [('overview','全片概览'),('ribbon','左下角卡面候选'),('story','卡面前后，按单回合核对'),('cuts','画面突变候选')]:
            out+=f'<h2>{label}</h2>'
            for sheet in d['sheets']:
                name=sheet['file']
                if not name.startswith(prefix):continue
                q=sheet['times']
                out+=f'<details id="{e(name[:-4])}" {"open" if prefix=="overview" else ""}><summary>{clock(q[0])} — {clock(q[-1])}　·　{len(q)} 帧</summary>'
                out+=f'<img loading="lazy" src="{quote(name,safe="")}"><p>从左到右，每行 5 张</p><small>'+"　".join(map(clock,q))+'</small></details>'
    else:
        fit=proof(dest)
        out+=fit+f'<h2>{d["frames"]} 个源帧</h2><p>按源视频显示时间排序，每行 5 张。视频为可变帧率时采样间距可能不同。</p>'
        for j in range(0,d['frames'],40):
            times=[clock(x[0]) for x in d['rows'][j:j+40]]
            out+=f'<details><summary>#{j+1}　{times[0]} — {times[-1]}</summary><img loading="lazy" src="detail-{j//40+1}.jpg"><small>'+"　".join(times)+'</small></details>'
    page(dest,dest.name,out)

def proof(dest,prefix=''):
    if not (dest/'fit.json').is_file():return ''
    s=read(dest/'fit.json')
    iscard="attempts" in s
    out=f'<section><b>L{s["level"]}　·　{s["frames"]} 帧　·　120 fps 对照</b><p>左边为原片局部，右边为自有模板。原片按显示时间重复帧，右边按模板时间采样。</p>'
    out+=f'<video controls muted playsinline preload="metadata" src="{prefix}compare.mp4"></video>'
    if iscard:
        out+=f'<strong>自动拟合　·　{len(s["attempts"])} 轮　·　估计主题色 {e(s["params"]["accent"])}</strong><p>'
        for label,x,y in zip(("横条展开","ID 稳定","开始离场"),s["reference"],s["replica"]):
            out+=f'{label}　{clock(x)} → {clock(y)}<br>'
        out+=f'</p><p>三个检测点最大偏差约 {s["max_error_ms"]} ms。源帧有采样误差。此数值不衡量字体、造型、粒子或整体相似度。省去人物照，未指定队标时使用首字。</p>'
    else:
        out+='<strong>逐帧观察后标定　·　VS 出现 / 数字分离 / 退场</strong><p>'+'　'.join(map(clock,s['reference']))+'</p><p>已检验三阶段可见、尾帧消失和解码帧数。造型与光效待审阅。</p>'
    return out+'</section>'

def collection(dest,profile,items):
    count=sum(d.get("samples",0) for d in items.values())
    out=f'<p>标准学习　 /　 {count:,} 个全片采样帧　　　重点复现　 /　 {sum((dest/k/"fit.json").exists() for k in items)} 段</p>'
    out+='<nav><a href="#effects">对照样片</a>　　 <a href="#rules">剪辑规则</a>　　 <a href="#evidence">逐帧证据</a>　　 <a href="profile.json">风格参数</a></nav>'
    out+='<h2 id="effects">重点效果</h2><p>L1 表示观察归纳，L2 表示已实现，L3 表示已通过列明的技术检查。审美验收由用户决定。</p>'
    for k in items:
        if (dest/k/"fit.json").exists():out+=f'<h3>{e(k)}</h3>'+proof(dest/k,quote(k)+'/')
    out+='<h2 id="rules">单回合怎样剪</h2><div class="grid">'
    for r in profile['rules']:
        out+=f'<section><b>{LABEL[r["topic"]]}　·　{e(r["when"])}</b><h3>{e(r["do"])}</h3><p>{e(r["avoid"])}</p>'
        if 'evidence' in r:
            key,a,b=r["evidence"]
            out+=f'<small>{e(key)}　{clock(a)} → {clock(b)}</small>'
            if r.get("image"):out+=f'<img loading="lazy" src="{quote(key)}/{quote(r["image"])}">'
        out+='</section>'
    out+='</div><h2 id="evidence">原片证据</h2>'
    for k,d in items.items():
        label=f'{len(d["cuts"])} 个切点候选，{len(d["ribbons"])} 段卡面候选' if 'cuts' in d else f'{d["frames"]} 个源帧'
        out+=f'<section><a href="{quote(k)}/index.html">{e(k)}　·　{label} ↗</a><p>{e(d["source"]["name"])}</p></section>'
    out+='<p>自动检测会漏检或重复。证据图可包含相邻回合，以文字标明的范围为准。原片与对照仅供个人分析，请勿随源码分发。</p>'
    page(dest,profile["name"],out)
