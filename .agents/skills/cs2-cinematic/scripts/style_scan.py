"""Reference measurements only. No CV libraries beyond the parser's NumPy."""
from pathlib import Path
from fractions import Fraction
import hashlib
import json
import subprocess as sp

import numpy as np

RATE=5
W,H=192,108

def save(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")

def digest(path):
    sha=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):
            sha.update(b)
    return sha.hexdigest()

def probe(media,path):
    if not path.is_file() or path.suffix.lower() not in (".mp4",".mov",".mkv",".webm",".avi",".m4v"):
        raise ValueError("需要本地视频")
    raw=sp.check_output([media/"ffprobe.exe","-v","error","-protocol_whitelist","file",
        "-select_streams","v:0","-show_entries","stream=width,height,avg_frame_rate,color_space,duration:format=duration",
        "-of","json",path],timeout=40)
    data=json.loads(raw)
    v=data["streams"][0]
    duration=float(v.get("duration",data["format"].get("duration",0)))
    if not 0<duration<=86400:raise ValueError("视频时长异常")
    return dict(name=path.name,sha256=digest(path),seconds=round(duration,4),
        fps=round(float(Fraction(v['avg_frame_rate'])),4),width=v["width"],height=v["height"],
        space=v.get("color_space","unknown"))

def raw(media,path,start,duration,filters,w,h):
    return [media/"ffmpeg.exe","-nostdin","-v","error","-xerror","-protocol_whitelist","file",
        "-ss",str(start),"-t",str(duration),"-i",path,"-map","0:v:0","-an","-sn","-dn",
        "-vf",filters+f"scale={w}:{h}:flags=area","-fps_mode","passthrough","-pix_fmt","rgb24","-f","rawvideo","pipe:1"]

def still(media,file,rgb):
    h,w=rgb.shape[:2]
    sp.run([media/"ffmpeg.exe","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{w}x{h}",
        "-i","pipe:0","-frames:v","1","-q:v","2","-update","1",file],input=rgb.tobytes(),check=True,timeout=40)

def montage(frames,cols):
    n,h,w,c=frames.shape
    rows=(n+cols-1)//cols
    grid=np.zeros((rows*cols,h,w,c),np.uint8)
    grid[:n]=frames
    return grid.reshape(rows,cols,h,w,c).transpose(0,2,1,3,4).reshape(rows*h,cols*w,c)

def measures(frames):
    rgb=frames.astype(np.float32)
    y=rgb@np.array([.213,.715,.072],np.float32)
    level=np.percentile(y,[5,50,95],axis=(1,2)).T
    chroma=np.ptp(rgb,axis=3).mean((1,2))
    # Approximate ID ribbon: dark horizontal plate, light centre type and lighter surroundings.
    edges=y[:,[91,92,98,99],22:42]
    line=y[:,93:98,22:42].max(axis=1)
    score=(edges<44).mean((1,2))*np.clip(((line>112).sum(1)-2)/7,0,1)
    score*=np.clip((line.mean(1)-edges.mean((1,2)))/55,0,1)
    return np.column_stack((level,chroma,score))

def transitions(change):
    change=np.asarray(change)
    if len(change)<3:return []
    pad=np.pad(change,5,mode='edge')
    local=np.median(np.lib.stride_tricks.sliding_window_view(pad,11),axis=1)
    hot=np.flatnonzero((change>26)&(change>local*1.65+6))
    peaks=[]
    for i in hot:
        if not peaks or i-peaks[-1]>=2:peaks.append(int(i))
        elif change[i]>change[peaks[-1]]:peaks[-1]=int(i)
    return peaks

def clusters(score):
    groups=[]
    for i in np.flatnonzero(np.asarray(score)>.44):
        if not groups or i-groups[-1][-1]>4:groups.append([])
        groups[-1].append(int(i))
    return [g for g in groups if len(g)>=3]

def scan(media,path,dest,start=0,end=None):
    meta=probe(media,path)
    end=meta['seconds'] if end is None else end
    if not 0<=start<end<=meta["seconds"]+.01:raise ValueError("学习范围超出原片")
    if end-start>3600:raise ValueError("请按一小时以内的片段分批分析")
    cmd=raw(media,path,start,end-start,f"fps={RATE},",W,H)
    chunks=[]
    delta=[]
    thumbs=[]
    prev=None
    with sp.Popen(cmd,stdout=sp.PIPE) as p:
        try:
            while buf:=p.stdout.read(50*W*H*3):
                f=np.frombuffer(buf,np.uint8).reshape(-1,H,W,3)
                chunks.append(measures(f))
                dx=np.diff(f.astype(np.int16),axis=0,prepend=f[:1] if prev is None else prev)
                delta.extend(np.abs(dx).mean((1,2,3)).tolist())
                prev=f[-1:].copy()
                thumbs.append(f.copy())
                if len(delta)>3601*RATE:raise ValueError("样本量异常")
            if p.wait(timeout=30) or not delta:raise ValueError("参考视频解码失败")
        finally:
            if p.poll() is None:p.kill()
    if abs(len(delta)/RATE-(end-start))>1:raise ValueError("采样时长与请求不符，请检查视频时间戳")
    m=np.vstack(chunks)
    def tiles(indexes):
        return np.stack([thumbs[j//50][j%50] for j in indexes])
    def sec(i):return round(start+i/RATE,3)
    cuts=transitions(delta)
    anchors=clusters(m[:,4])
    sheets=[]
    for title,ids in [('overview',np.linspace(0,len(m)-1,min(32,len(m)),dtype=int).tolist()),
                      ('ribbon',[g[len(g)//2] for g in anchors]),('cuts',cuts)]:
        for page,i in enumerate(range(0,len(ids),40)):
            indexes=ids[i:i+40]
            file=f"{title}-{page+1}.jpg"
            still(media,dest/file,montage(tiles(indexes),5))
            sheets.append(dict(file=file,times=list(map(sec,indexes))))
    for i,g in enumerate(anchors):
        indexes=list(range(max(0,g[0]-12),min(len(m),g[0]+48),3))
        file=f"story-{i+1}.jpg"
        still(media,dest/file,montage(tiles(indexes),5))
        sheets.append(dict(file=file,times=list(map(sec,indexes))))
    save(dest/'samples.json',dict(rate=RATE,start=start,columns=['p05','p50','p95','chroma','card','change'],
                                  rows=np.column_stack((m,delta)).round(3).tolist()))
    summary=dict(source=meta,start=start,end=end,samples=len(m),rate=RATE,
        median=np.median(m[:,:4],axis=0).round(1).tolist(),cuts=list(map(sec,cuts)),
        ribbons=[[sec(g[0]),sec(g[-1]+1)] for g in anchors],sheets=sheets)
    save(dest/'scan.json',summary)
    print(meta["name"],len(m),"samples",len(cuts),"cut candidates",len(anchors),"ID candidates",flush=True)
    return summary
