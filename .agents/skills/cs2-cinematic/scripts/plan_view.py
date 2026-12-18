"""Static offline report. Escape all demo-provided text; no embedded script or external resource."""
from html import escape

def h(text):
    return escape(str(text),quote=True)

def mm(seconds):
    n=round(seconds*100)
    return f"{n//6000:02d}:{(n//100)%60:02d}.{n%100:02d}"

STYLE="""
:root{color-scheme:dark;--ink:#edf5f1;--muted:#afc2bb;--mint:#87e8b3;--rule:#2c3937}
*{box-sizing:border-box}body{background:#101616;color:var(--ink);font:15px/1.7 'Microsoft YaHei UI',sans-serif;margin:0}
main{max-width:1210px;margin:32px auto;padding:0 3%}h1,h2,p{margin:6px 0}h1{font-size:clamp(24px,4vw,40px);line-height:1.35}
h2{font-size:21px;margin-top:28px}small,td.note,p{color:var(--muted)}.cap,.num,code{color:var(--mint);font:600 14px/1.6 Consolas,monospace}
.cap{letter-spacing:.1em}a{color:var(--mint);text-underline-offset:4px}nav{margin:20px 0}nav a{margin-right:24px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:20px 0}
.stat{background:#1b2625;padding:15px 18px;border-radius:8px}b{font-weight:600}.stat b{display:block;font:600 23px/1.6 Consolas,sans-serif}
.scroll{overflow-x:auto}table{border-collapse:collapse;min-width:715px;width:100%;text-align:left}td,th{padding:10px 9px;border-bottom:1px solid var(--rule);vertical-align:top}
th{color:var(--muted);font-weight:500}td{max-width:400px;overflow-wrap:anywhere}tr:target,tr:hover{background:#233331}
td.num{white-space:nowrap}.axis{height:11px;min-width:110px;background:#313f3f;border-radius:5px;margin:6px 0;position:relative}
.axis i{height:100%;min-width:3px;position:absolute;border-radius:4px;background:#79a6bd}.axis i.a{background:var(--mint)}
footer{margin:32px 0;color:var(--muted);font-size:13px}summary{cursor:pointer;color:var(--mint);padding-top:15px}
"""
def document(title,body):
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" '
            'content="default-src \'none\'; style-src \'unsafe-inline\'"><title>'+h(title)+'</title><style>'+
            STYLE+'</style><main><div class="cap">CS2 CINEMATIC　/　OFFLINE　·　04</div><h1>'+h(title)+
            '</h1>'+body+'<footer>仅供本地使用。没有启动游戏或生成录制指令。分享前请检查选手名称与比赛信息。</footer></main></html>')

def table(heads,rows):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+h(c)+'</th>' for c in heads)+\
           '</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'

def row(cells,key=""):
    return '<tr id="'+h(key)+'">'+''.join('<td>'+x+'</td>' for x in cells)+'</tr>'

def stats(items):
    return '<div class="stats">'+''.join('<div class="stat"><small>'+h(k)+'</small><b>'+h(v)+'</b></div>' for k,v in items)+'</div>'

def roster(meta):
    return {who["id"]:who["name"] for who in meta["roster"]}

def index_page(meta):
    names=roster(meta)
    body='<p>'+h(meta["demo"])+'</p>'+stats([("地图",meta["map"]),("正式回合",len(meta["rounds"])),("玩家",len(names))])
    body+='<p>回合范围从冻结结束到胜负判定。按玩家昵称和回合选择，不需要手动提供 Tick。</p>'
    body+='<h2>本场选手</h2><p>'+h("　/　".join(names.values()))+'</p><h2>回合索引</h2>'
    rows=[]
    for r in meta["rounds"]:
        counts="　".join(f"{names.get(k,'未知')} ×{v}" for k,v in r["kills"].items())
        rows.append(row([str(r["round"]),f'{r["start"]} – {r["end"]}',str(r["plant"] or "—"),h(r["winner"]),h(counts)],str(r["start"])))
    body+=table(["回合","起止 Tick","下包 Tick","胜方","有效击杀"],rows)
    body+="".join("<p>"+h(n)+"</p>" for n in meta["notes"])
    return document("比赛回合索引",body)

def plan_page(meta,p):
    names=roster(meta)
    a,b=p["range"]
    count=len(p["kills"])
    clutch=p["clutch"]
    label=f'1v{clutch["opponents"]}' if clutch else f'{count}K'
    title=f'{p["card"]} · {label}　/　{p["map"]} R{p["round"]:02}'
    body=f'<p>Demo 选手　{h(p["player"]["name"])}　 ·　卡面 ID　{h(p["card"])}　 ·　{h(p["winner"])} 胜　 ·　{h(p["reason"])}</p>'
    body+='<p>1920 × 1080　/　120 FPS 输出　/　270° 快门　/　绿色准星　/　原生击杀栏</p>'
    body+=stats([("有效击杀",count),("镜头需求",len(p["shots"])),("必录素材",str(p["required"]["takes"])+" 条"),
                 ("全部素材",str(p["all"]["takes"])+" 条"),("源素材时长",str(p["all"]["seconds"])+" s")])
    body+='<nav><a href="#events">关键事件</a><a href="#shots">镜头设计</a><a href="#takes">采集清单</a><a href="#cameras">候选机位</a><a href="index.html">比赛索引</a></nav>'
    body+='<h2 id="events">关键事件</h2><p>时间从冻结结束算起，Tick 对应 Demo 原始事件。残局人数取自当时存活状态。</p>'
    events=[]
    if clutch:
        events.append((clutch["tick"],"残局开始",label))
    for j,e in enumerate(p["kills"],1):
        target=e["actor"]["name"]
        events.append((e["tick"],f"第 {j} 杀",f'{target} · {e["weapon"]}'+(" · 爆头" if e.get("headshot") else "")))
    for f in p["flashes"]:
        if f["throw_tick"] is not None:
            events.append((f["throw_tick"],"主角投闪","投掷动作"))
        events.append((f["tick"],"主角闪光弹起爆","　".join(v["name"]+f' {v["seconds"]:.2f} s' for v in f["victims"]) or "未确认敌方受闪"))
    for e in p["objectives"]:
        what={"bomb_beginplant":"开始下包","bomb_planted":"下包完成","bomb_begindefuse":"开始拆包",
              "bomb_abortdefuse":"中断拆包","bomb_defused":"拆包成功","bomb_exploded":"炸弹爆炸"}
        events.append((e["tick"],what.get(e["kind"],e["kind"]),e.get("actor",{}).get("name","—")))
    clock={e["tick"]:e["elapsed"] for e in p["events"]}
    body+=table(["回合经过","Tick","事件","对象及细节"],[row([mm(clock.get(t,(t-p["round_start"])/p["tick_rate"])),str(t),h(k),h(d)],"e"+str(i)) for i,(t,k,d) in enumerate(sorted(events))])
    body+='<h2 id="shots">镜头设计</h2><p>按比赛事件排序，可选镜头允许重叠。点击素材编号跳到对应采集条目。</p>'
    rows=[]
    for s in p["shots"]:
        note=s["camera"]["direction"]
        if s.get("overlay"):
            note+=" · "+s["overlay"]+(" 居中" if s["position"]=="center" else " 左下角")
        if s.get("kill_ticks") and len(s["kill_ticks"])>1:
            note+=" · 保持连拍，中间不切镜"
        rows.append(row([s["id"],h(s["title"]),h(names.get(s["target"],"未知")),str(s["event_tick"]),h(note),
                         f'<a href="#{s["source"]}">{s["source"]}</a>'],s["id"]))
    body+=table(["镜头","内容","跟踪对象","锚点 Tick","拍摄意图","素材"],rows)
    body+='<h2 id="takes">采集清单</h2><p>A 为第一人称必录，B 为第三人称补拍。进度条相对本次选定范围。预跳转只用于进入机位，不计入素材时长。</p>'
    rows=[]
    for v in p["takes"]:
        pos=100*(v["start_tick"]-a)/(b-a)
        span=100*(v["end_tick"]-v["start_tick"])/(b-a)
        bar=f'<div class="axis"><i class="{v["priority"].lower()}" style="left:{pos:.3f}%;width:{span:.3f}%"></i></div>'
        links=" ".join(f'<a href="#{sid}">{sid}</a>' for sid in v["shots"])
        rows.append(row([v["id"]+" · "+v["priority"],str(v["pre_roll_tick"]),f'{v["start_tick"]} – {v["end_tick"]}'+bar,
                         str(v["fps"]),f'{v["seconds"]:.2f} s',links],v["id"]))
    body+=table(["素材","预跳转","录制 Tick 范围","FPS","时长","对应镜头"],rows)
    body+=f'<p>按未压缩 YUV420p 粗估，必录约 {p["required"]["raw_gib"]} GiB，含补拍约 {p["all"]["raw_gib"]} GiB。实际占用取决于编码及缓存。</p>'
    body+='<h2 id="cameras">候选机位</h2><p>展开查看位置和角度。XYZ 为地图坐标，角度单位为度。机位还未实拍。</p>'
    for s in p["shots"]:
        cam=s["camera"]
        if not cam["keys"]:
            continue
        body+=f'<details><summary>{s["id"]} · {h(s["title"])}　FOV {cam["fov_hint"]}°</summary>'
        body+=table(["Tick","X / Y / Z","俯仰","水平角"],[row([str(k["tick"])," / ".join(map(str,k["xyz"])),
                    str(k["pitch"]),str(k["yaw"])]) for k in cam["keys"]])+"</details>"
    body+="".join("<p>"+h(n)+"</p>" for n in p["notes"])
    return document(title,body)
