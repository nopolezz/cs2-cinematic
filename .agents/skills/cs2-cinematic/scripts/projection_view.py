"""Offline browser for projection evidence. Only a small subset of poses is embedded."""
import json


def page(r):
    parts=[]
    for s in r["segments"]:
        row={k:v for k,v in s.items() if k not in ("frames","raw_projection")}
        row["clock"]=[[z["interval"][0],z["raw"],*z["exposure"]] for z in s["frames"]]
        if s.get("samples"):
            row["samples"]=[dict(p,pose=s["raw_projection"][s["frames"][p["local"]]["raw"]-s["first"]])
                            for p in s["samples"]]
        parts.append(row)
    data=json.dumps(dict(parts=parts,kills=r["kills"],round=r["round"],design=r["design"]["shots"]),
                    ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<","\\u003c")
    return HTML.replace("/*DATA*/",data)


HTML="""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>原片投影与时间映射</title>
<style>
*{box-sizing:border-box}body{font:15px/1.7 "Microsoft YaHei UI",sans-serif;background:#0b121b;color:#e5eef7;margin:0}
main{max-width:1080px;padding:32px 4%;margin:auto}section{background:#162231;padding:18px;border:1px solid #293a4e;border-radius:14px;margin:16px 0}
h1,h2{margin:0 0 8px}small,a,b{color:#7be5c7}p,summary{color:#bccee2;margin:8px 0}small{letter-spacing:2px}
button,input,select{font:inherit;background:#203249;color:#edf4ff;padding:6px 10px;border:1px solid #48637f;border-radius:6px}
button,select,summary{cursor:pointer}button:hover,.on{background:#2f705f}input[type=number]{width:142px}
nav{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}figure{margin:12px 0;position:relative}img,svg{width:100%;display:block}svg{position:absolute;inset:0}
td{border-bottom:1px solid #304152;padding:6px}table{width:100%;border-collapse:collapse}
@media(max-width:640px){main{padding:14px}section{padding:12px}h1{font-size:24px}select{max-width:100%}body{font-size:14px}}
</style><main><small>CS2 CINEMATIC　 /　02-B1</small><h1 id="title"></h1>
<section><h2>查时间线</h2><nav><select id="unit"><option value="tick">Demo Tick</option><option value="frame">成片帧号</option><option value="raw">当前片段原片帧号</option></select>
<input id="num" type="number" step="any" aria-label="查找位置"><button id="go">定位</button></nav>
<nav id="kills"></nav><div id="result"></div><p>点击命中结果可切换片段。帧号从 0 开始，同一 Tick 可能用于多个机位。快门列仅列有效混合帧。</p></section>
<section><h2>实录机位与原片</h2><nav><select id="select" aria-label="选择片段"></select><label><input id="show" type="checkbox" checked> 显示投影</label></nav>
<p id="info"></p><nav id="choices"></nav><figure id="photo"><img id="im" alt="原片抽样"><svg id="drawing" viewBox="0 0 1920 1080"></svg></figure>
<div id="caption"></div><p>青色为主角估算范围，黄色为关联人物，紫色十字为事件位置。切边在近景中很常见。图中为原片坐标，没有套用成片变焦、景深或后期叠层。切换时间时仅展示下方标明的最近抽帧。</p></section>
<section><details><summary>单独查看设计机位预检</summary><p>按候选区间逐 Tick 投影，不作为旧片的实录证据。死亡后或轨迹缺失时不继续推算。</p><table id="plan"></table></details></section>
<p>视场角按 4:3 基准估算。采集日志仅提供起点与机位关键帧，无法还原渲染器逐帧回调。不能由投影断定实际可见性。</p>
<a href="projection.json">打开完整投影与帧映射数据 ↗</a></main><script>
const data=/*DATA*/, parts=data.parts,$=id=>document.getElementById(id);
const label={recorded:'实录关键帧',pov:'第一人称 · 仅时间',archive:'历史映射 · 仅时间',missing:'缺少录制证据'};
const state={inside:'框内',partial:'切边',offscreen:'出画',behind:'镜后',near_plane:'近裁面',outside_track:'轨迹外',death_transition:'死亡过渡',not_alive:'已阵亡',track_gap:'轨迹缺口'};
const counts=x=>Object.entries(x).map(([k,v])=>(state[k]||k)+' '+v).join(' · ');
$('title').textContent='R'+data.round+'　原片定位与投影';
function button(el,title,handler,on=false){const b=document.createElement('button');b.textContent=title;b.onclick=handler;b.className=on?'on':'';$(el).append(b)}
function draw(tag,attrs){
 const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
 for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
 $('drawing').append(n)
}
function body(p,color){
 if(!p)return;
 if(p.box){const [x,y,x1,y1]=p.box;draw('rect',{x,y,width:x1-x,height:y1-y,fill:'none',stroke:color,'stroke-width':4})}
 const m=p.marks||{};
 for(const [a,b] of [['head','chest'],['chest','hip'],['left','right'],['left','chest'],['right','chest'],['hip','knee_l'],['hip','knee_r'],['knee_l','foot_l'],['knee_r','foot_r']]){
  if(m[a]&&m[b])draw('line',{x1:m[a][0],y1:m[a][1],x2:m[b][0],y2:m[b][1],stroke:color,'stroke-width':4})
 }
 for(const q of Object.values(m))if(q)draw('circle',{cx:q[0],cy:q[1],r:7,fill:color,stroke:'#111827','stroke-width':2})
}
function choose(s,n=0){
 $('select').value=s.index;$('choices').replaceChildren();$('drawing').replaceChildren();$('caption').textContent='';
 $('info').textContent=label[s.mode]+'　'+s.source+'　原片 '+s.fps+' fps　'+(s.same_keys===false?'与预演不同，按实录计算':s.same_keys?'与预演一致':'');
 $('photo').hidden=!s.samples;
 if(!s.samples)return;
 const pick=s.samples.reduce((a,b)=>Math.abs(a.local-n)<=Math.abs(b.local-n)?a:b);
 for(const p of s.samples)button('choices','原片 '+s.clock[p.local][1],()=>choose(s,p.local),p===pick);
 const pose=pick.pose,raw=s.clock[pick.local][1];
 $('im').src=pick.file;body(pose.target,'#35ffe2');body(pose.focus,'#ffb339');
 if(pose.event_point){let [x,y]=pose.event_point;draw('path',{d:'M'+(x-20)+' '+y+'h40 M'+x+' '+(y-20)+'v40',stroke:'#ef81ff','stroke-width':6})}
 const box=pose.target.box;
 const close=s.kind==='finish'||(box&&box[3]-box[1]>1620);
 $('caption').textContent='抽帧 '+raw+'　Tick '+(s.origin+raw*64/s.fps).toFixed(3)+'　对应成片 '+(s.a+pick.local)+'　'+state[pose.target.state]+(close?'　近景需复看，低头和前倾可使估算点明显偏移。':'');
}
function find(){
 $('result').replaceChildren();
 const u=$('unit').value,x=$('num').valueAsNumber;
 let hits=0;
 for(const s of parts){
  if(u==='raw'&&s.index!==Number($('select').value))continue;
  const pos=u==='tick'?s.first+(x-s.lo)*s.fps/64:x;
  if(u==='tick'&&!(x>=s.lo&&x<s.hi))continue;
  for(let j=0;j<s.clock.length;j++){
   const [lo,raw,a,b]=s.clock[j],hi=j+1<s.clock.length?s.clock[j+1][0]:s.first+s.count;
   if(!(u==='frame'?x===s.a+j:u==='tick'?lo<=pos&&pos<hi:Number.isInteger(x)&&a<=x&&x<=b))continue;
   button('result',s.shot+' / '+s.index+'　成片 '+(s.a+j)+'　代表原片 '+raw+'　快门 '+a+'–'+b+'　中心 Tick '+(s.origin+(lo+hi)*32/s.fps).toFixed(3),()=>choose(s,j));
   if(!hits++)choose(s,j);
  }
 }
 if(!hits)$('result').textContent='该位置未入剪或不在当前采样范围内。'
}
for(const s of parts)$('select').add(new Option(s.index+' · '+s.shot+'　'+label[s.mode],s.index));
for(const [tick,f] of Object.entries(data.kills))button('kills','击杀 '+tick,()=>{$('unit').value='frame';$('num').value=f;find()});
for(const s of data.design){const tr=$('plan').insertRow();tr.insertCell().textContent=s.shot;tr.insertCell().textContent=counts(s.states)}
$('select').onchange=()=>choose(parts[$('select').value-1]);
$('show').onchange=()=>{$('drawing').style.display=$('show').checked?'block':'none'};
$('go').onclick=find;
const start=parts.find(s=>s.samples)||parts[0];$('unit').value='frame';$('num').value=Math.floor((start.a+start.b)/2);find()
</script></html>"""
