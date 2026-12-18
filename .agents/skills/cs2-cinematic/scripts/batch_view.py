"""Self-contained local camera review. No scripts or URLs from demo text."""
import html
import json
import math
import re
from director import pose


def plot(entry):
    c=entry["camera"]["selected"]
    targets=c["targets"]
    a,b=entry["span"]
    data=[]
    for i,p in enumerate(targets):
        t=a+(b-a)*i/(len(targets)-1)
        eye,aim,fov=pose(c["keys"],t)
        data.append([round(t),*eye[:2],*p[:2],math.atan2(aim[1]-eye[1],aim[0]-eye[0]),fov])
    x=[p[j] for p in data for j in (1,3)]
    y=[p[j] for p in data for j in (2,4)]
    scale=min(370/max(1,max(x)-min(x)),142/max(1,max(y)-min(y)))
    cx=(max(x)+min(x))/2
    cy=(max(y)+min(y))/2
    for line in data:
        for j in (1,3):
            line[j]=round(216+(line[j]-cx)*scale,1)
            line[j+1]=round(104-(line[j+1]-cy)*scale,1)
    return json.dumps(data,allow_nan=False)


def page(report):
    esc=lambda v:html.escape(str(v))
    jobs=report["jobs"]
    rows=[]
    total=sum((e["job"]["end"]-e["job"]["begin"])/64 for e in jobs)
    done=sum(e["state"]=="done" for e in jobs)
    flagged=sum(bool(e.get("camera",{}).get("warnings")) for e in jobs)
    labels=dict(queued="待录" if report["live"] else "离线规划",running="录制中",stopped="已停止",done="核对通过")
    for e in jobs:
        j=e["job"]
        ident=esc(e["id"])
        seconds=(j["end"]-j["begin"])/64
        detail="原生准星与击杀信息 · "+" / ".join(map(esc,e["shots"]))
        visual='<div class="pov">＋<small>第一人称</small></div>'
        if "camera" in e:
            r=e["camera"]
            m=r["selected"]["metrics"]
            warnings=" · ".join(r["warnings"]) or "抽查实拍画面"
            detail=f'<b>{esc(r["selected"]["name"])}</b>　{r["options"]} 个候选<br>'
            if m["unsupported"] is not None:
                detail+=f'机位离网 {m["unsupported"]:.0%}　视线采样离网 {m["gaps"]:.0%}<br>'
            detail+=f'构图偏离 {m["off_center"]:.0%}　峰值横摇 {m["pan"]}°/s<br>'
            detail+=f'<span class="{"warn" if r["warnings"] else "fine"}">{esc(warnings)}</span>'
            detail+='<footer>'+''.join(f'<a href="{ident}-{i}.json">{label}</a>' for i,label in
                                     enumerate(("推荐机位","备选一","备选二")[:1+len(r["backups"])]))+'</footer>'
            visual=f"""<div class="stage" data-pts='{plot(e)}'><canvas width="864" height="416"></canvas>
            <input aria-label="镜头时间" type="range" min="0" max="{len(r['selected']['targets'])-1}" value="0"><output></output></div>"""
        if e.get("review"):
            detail+='<p class="warn">'+esc(e["review"])+'</p>'
        if "result" in e:
            res=e["result"]
            assert re.fullmatch("[ST][0-9]+-CINE[0-9a-f]{12}",res["folder"])
            detail+=f'<p><a href="../../takes/{res["folder"]}/preview.mp4">▶ 120 fps 预览</a>　可用 {res["usable"]}/{res["frames"]} 帧</p>'
        rows.append(f"""<article><section><small>{ident}　/　{labels[e['state']]}</small>
        <h2>{esc(e['title'])}</h2><p>{j['begin']} – {j['end']-1} tick　·　{seconds:.2f} s　·　{j['fps']} fps</p>
        {detail}</section>{visual}</article>""")
    top=f"""<header>CS2 CINEMATIC　 /　 06　 ·　 {esc(report['map'])}　 /　 R{report['round']:02d}</header>
    <h1>{"采集进度" if report["live"] else "离线机位预演"}</h1>
    <h3>{len(jobs)} 条素材　 {total:.2f} 秒　 {flagged} 条需复核　 {done} 条已完成</h3>
    <p>{esc(report['navigation'])}　 ·　 未压缩估算含 Demo 副本 {report['estimate']/1024**3:.2f} GiB</p>
    <p>拖动滑块查看俯视轨迹。<b>绿色为相机</b>，橙色为主体。图示仅覆盖分镜区间，素材可能另含首尾余量。<br>
    离网比例仅提示机位与视线风险。墙体、烟雾和人物遮挡仍需实拍检查。刷新页面查看录制进度。</p>"""
    return HEAD+top+"".join(rows)+SCRIPT


HEAD="""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>采集与机位 · CS2 Cinematic</title><style>
*{box-sizing:border-box}body{margin:4vw auto;padding:0 20px;max-width:1080px;background:#0c1516;color:#e5efee;font:15px/1.8 'Microsoft YaHei',sans-serif}
article{background:#132224;display:grid;grid-template-columns:1fr 1fr;gap:20px;border:1px solid #294143;border-radius:14px;padding:24px;margin:20px 0}
header,small,b,.fine,a{color:#71e6b4}small,header{letter-spacing:2px}h1{font-size:34px}h2{margin:4px 0;font-size:22px}
h3{font-weight:500}p{color:#a7bdbe;margin:4px 0 12px}a{margin-right:16px}footer{margin-top:12px}
canvas{width:100%;display:block;background:#0d191b;border-radius:8px}input{width:70%;accent-color:#71e6b4;vertical-align:middle}
output{margin-left:12px;font:13px monospace}.pov{display:grid;place-content:center;text-align:center;font-size:40px;color:#71e6b4}
.pov small{font-size:13px}.warn{color:#ffbf7d}@media(max-width:740px){article{grid-template-columns:1fr}.pov{display:none}}
</style>"""
SCRIPT="""<script>
for(const el of document.querySelectorAll('.stage')){
 const pts=JSON.parse(el.dataset.pts),slider=el.querySelector('input'),g=el.querySelector('canvas').getContext('2d');
 g.scale(2,2);
 function draw(){
  g.clearRect(0,0,432,208);
  for(let j=1;j<=3;j+=2){
    g.strokeStyle=j===1?'#60cbac':'#ffae67';g.lineWidth=1.5;g.beginPath();
    for(const p of pts)g.lineTo(p[j],p[j+1]);g.stroke();
  }
  const [t,x,y,u,v,r,f]=pts[+slider.value];el.querySelector('output').textContent='T '+t;
  const d=Math.max(35,Math.hypot(x-u,y-v)*1.15);
  g.fillStyle='#72eaba21';g.beginPath();g.moveTo(x,y);g.arc(x,y,d,-r-f*Math.PI/360,-r+f*Math.PI/360);g.closePath();g.fill();
  g.strokeStyle='#87aaa9';g.setLineDash([4,4]);g.beginPath();g.moveTo(x,y);g.lineTo(u,v);g.stroke();g.setLineDash([]);
  for(const [a,b,c] of [[x,y,'#71e6b4'],[u,v,'#ffae67']]){
    g.fillStyle=c;g.beginPath();g.arc(a,b,5,0,7);g.fill();
  }
 }
 slider.oninput=draw;draw();
}
</script></html>"""
