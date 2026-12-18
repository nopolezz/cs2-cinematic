"""Sample source presentation times. Fit a reusable version of the built-in ID animation."""
import re
import subprocess as sp
import tempfile
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from style_scan import probe,save,raw,montage,still
from style_profile import card

def window(media,path,a,b,kind,dest):
    meta=probe(media,path)
    if not 0<=a<b<=meta["seconds"]+.01 or (b-a)*max(1,meta["fps"])>900 or b-a>15:
        raise ValueError("请指定原片内 15 秒、900 帧以内的重点区间")
    crop="scale=1920:1080,crop=640:272:0:808," if kind=="card" else ""
    if kind=="title":crop="scale=1920:1080,crop=960:540:480:270,"
    w,h=(640,272) if kind=="card" else (480,270)
    cmd=raw(media,path,a,b-a,crop+"showinfo,",w,h)
    cmd[cmd.index("error")]="info"
    cmd[cmd.index("-vf"):cmd.index("-vf")]=["-frames:v","901"]
    result=sp.run(cmd,capture_output=True,check=True,timeout=90)
    f=np.frombuffer(result.stdout,np.uint8).reshape(-1,h,w,3)
    pts=[round(a+float(x),6) for x in re.findall(rb"Parsed_showinfo[^\r\n]*?\bn:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([0-9.e+-]+)",result.stderr)]
    if not 3<=len(f)<=900 or len(f)!=len(pts) or any(y<=x for x,y in zip(pts,pts[1:])):
        raise ValueError("请缩小片段或检查源帧时间戳")
    rgb=f[:,::4,::4].astype(np.float32)
    y=rgb@np.array([.213,.715,.072],np.float32)
    dif=np.abs(np.diff(rgb,axis=0,prepend=rgb[:1])).mean((1,2,3))
    samples=np.column_stack([pts,y.mean((1,2)),np.ptp(rgb,axis=3).mean((1,2)),dif])
    for i in range(0,len(f),40):
        still(media,dest/f"detail-{i//40+1}.jpg",montage(f[i:i+40,::2,::2],5))
    report=dict(source=meta,start=a,end=b,kind=kind,frames=len(f),columns=["pts","mean","chroma","change"],
                rows=samples.round(5).tolist())
    save(dest/"detail.json",report)
    return report,f,np.array(pts)

def trace(f):
    # Identify the plate, stable glyphs and first dark tile. Normalized to 640x272.
    y=f[:,::2,::2].mean(3)
    chip=(y[:,54:87,47:79]<34).mean((1,2))
    panel=(y[:,[54,55,56,88,89,90],113:196]<44).mean((1,2))
    name=y[:,60:84,112:210]
    template=np.median(name[len(f)//3:len(f)*2//3],axis=0)
    ink=template>105
    if ink.sum()<45:raise ValueError("稳定 ID 区文字不足，请检查版式和时间窗")
    err=np.abs(name-template)[:,ink].mean(1)
    return np.column_stack([chip,panel,err])

def events(t,z):
    def seek(test,after=0):
        ids=np.flatnonzero(test & (np.arange(len(t))>=after))
        if not len(ids):raise ValueError("未找到完整卡面，检查菱形、横条和离场范围")
        return int(ids[0])
    def sustained(test):return test & np.r_[test[1:],False]
    opened=seek(sustained(z[:,1]>.74))
    fixed=seek(sustained(z[:,2]<29),opened)
    leave=seek(sustained(z[:,2]>48),max(fixed+2,len(t)//2))
    return np.asarray([t[opened],t[fixed],t[leave]])

def accent(f):
    # Use the brightest saturated pixels on the border, excluding faces, logo and glyphs.
    rgb=f[len(f)//3:2*len(f)//3:3,93:107,218:435].reshape(-1,3).astype(float)
    vivid=rgb[np.ptp(rgb,axis=1)>60]
    if len(vivid)<60:return "#CAD1DC"
    hues=vivid/np.maximum(vivid.max(1,keepdims=True),1)
    return "#%02X%02X%02X"%tuple(np.rint(255*np.median(hues,axis=0)).astype(int))

def phases(ratios):
    bar,stable,exit=ratios
    return [round(float(q),5) for q in (bar*.76,bar+.18*(stable-bar),stable,exit)]

def render(media,dest,text,data):
    from render_edit import compile_tools,layer
    args=SimpleNamespace(card_color=data["accent"],card_layer=None,logo=None,phases=data["phases"])
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work=Path(tmp)
        compile_tools(work,["Card"])
        mov=layer(media,work,dict(kind="card",text=text),args)
        rawbuf=sp.check_output([media/"ffmpeg.exe","-v","error","-i",mov,"-pix_fmt","rgba","-f","rawvideo","pipe:1"],timeout=80)
    rgba=np.frombuffer(rawbuf,np.uint8).reshape(600,272,640,4)
    bg=np.linspace([55,72,94],[140,150,158],640,dtype=np.float32)
    out=np.empty((600,272,640,3),np.uint8)
    for i,v in enumerate(rgba):
        alpha=v[:,:,3:4].astype(np.float32)/255
        out[i]=v[:,:,:3]*alpha+bg*(1-alpha)
    return out

def compare(media,dest,reference,pts,a,b,frames):
    count=round((b-a)*120)
    ix=np.maximum(0,np.searchsorted(pts,a+np.arange(count)/120,side="right")-1)
    h,w=frames.shape[1:3]
    cmd=[media/"ffmpeg.exe","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{2*w}x{h}","-r","120","-i","pipe:0",
        "-an","-c:v","libx264","-crf","14","-pix_fmt","yuv420p","-movflags","+faststart",dest/"compare.mp4"]
    with sp.Popen(cmd,stdin=sp.PIPE) as p:
        for i,j in enumerate(ix):
            p.stdin.write(np.hstack([reference[j],frames[i*len(frames)//count]]).tobytes())
        p.stdin.close()
        if p.wait(timeout=90):raise ValueError("对照样片编码失败")
    result=sp.check_output([media/'ffprobe.exe','-v','error','-count_frames','-select_streams','v:0',
        '-show_entries','stream=nb_read_frames,avg_frame_rate','-of','csv=p=0',dest/'compare.mp4'],timeout=60)
    if set(result.decode().strip().split(','))!={"120/1",str(count)}:raise ValueError("样片复核失败")
    return count

def fit(media,path,a,b,dest,text):
    report,f,t=window(media,path,a,b,"card",dest)
    z=trace(f)
    target=events(t,z)
    if target[0]-a<.12 or target[-1]-target[1]<.25 or z[:,0].max()<.45:
        raise ValueError("当前时间窗缺少完整的旋入和稳定停留，请尝试 detail 逐帧观察")
    q=(target-a)/(b-a)
    color=accent(f)
    best=None
    attempts=[]
    for i in range(3):
        try:data=card(dict(accent=color,phases=phases(q)))
        except ValueError:
            if best:break
            raise
        rendered=render(media,dest,text,data)
        rz=trace(rendered)
        got=events(np.arange(600)*(b-a)/600+a,rz)
        diff=target-got
        error=float(np.max(abs(diff)))
        attempts.append(dict(params=data,delta_ms=(diff*1000).round(1).tolist()))
        if best is None or error<best[0]:
            best=(error,data,rendered,got)
        else:break
        if error<=max(.02,1/report["source"]["fps"]):break
        q=q+diff/(b-a)
    error,data,rendered,got=best
    n=compare(media,dest,f,t,a,b,rendered)
    passed=error<=max(.06,1/report["source"]["fps"])
    fit=dict(level=3 if passed else 2,reference=target.round(4).tolist(),replica=got.round(4).tolist(),
        frames=n,max_error_ms=round(error*1000,1),attempts=attempts,params=data,
        signals=z.round(3).tolist())
    save(dest/"fit.json",fit)
    if passed:save(dest/"profile.json",dict(schema="cs2-style/1",name=dest.name,card=data,rules=[]))
    return fit

def title(media,path,a,b,dest,markers,number):
    from render_edit import compile_tools,layer
    from style_profile import beats
    if not markers or number not in range(1,6):raise ValueError("需提供三个原片时点和实际人数")
    report,f,t=window(media,path,a,b,"title",dest)
    marks=[float(t[np.argmin(abs(t-x))]) for x in markers if a<x<b]
    ratios=beats([round((x-a)/(b-a),6) for x in marks])
    args=SimpleNamespace(beats=ratios)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work=Path(tmp)
        compile_tools(work,["Titles"])
        mov=layer(media,work,dict(kind="clutch",text=f"1v{number}"),args)
        buf=sp.check_output([media/"ffmpeg.exe","-v","error","-i",mov,"-vf","scale=480:270","-pix_fmt","rgba","-f","rawvideo","pipe:1"],timeout=60)
    rgba=np.frombuffer(buf,np.uint8).reshape(384,270,480,4)
    frames=np.empty_like(rgba[:,:,:,:3])
    for j,v in enumerate(rgba):
        alpha=v[:,:,3:4].astype(np.float32)/255
        frames[j]=v[:,:,:3]*alpha+[40,53,70]*(1-alpha)
    n=compare(media,dest,f,t,a,b,frames)
    checks=[int(np.count_nonzero(rgba[round((x+y)*191.5),:,:,3]>128)) for x,y in zip([0]+ratios,ratios)]
    if min(checks)<100 or np.any(rgba[-1,:,:,3]):raise ValueError("数字动画显隐检查失败")
    fit=dict(level=3,reference=marks,frames=n,params=ratios,opaque_pixels=checks)
    save(dest/"fit.json",fit)
    save(dest/"profile.json",dict(schema="cs2-style/1",name=dest.name,beats=ratios,rules=[]))
    return fit
