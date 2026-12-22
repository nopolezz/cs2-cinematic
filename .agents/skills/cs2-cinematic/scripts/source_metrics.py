"""02-A: sequential FFmpeg decode. Keep numeric summaries only, never raw frames."""
from fractions import Fraction
import subprocess as sp
import tempfile

import numpy as np
from cutlist import require


def packet_clock(media,path,stream):
    raw=sp.check_output([media/"ffprobe.exe","-v","error","-select_streams","v:0",
                         "-show_entries","packet=pts","-of","csv=p=0",path],timeout=120)
    pts=sorted(int(row.split(b",")[0]) for row in raw.splitlines() if row.strip())
    step=1/(Fraction(stream["time_base"])*Fraction(stream["avg_frame_rate"]))
    require(pts and len(pts)==int(stream["nb_frames"]),"视频包数或 PTS 缺失")
    return [n for n,(a,b) in enumerate(zip(pts,pts[1:]),1) if b-a!=step]


def panels(y,u,v):
    # CS2 16:9 lower-centre progress panel. Require flat green fill, contrast
    # against the immediate surround, and bright glyphs, not just green scenery.
    green=(u<116)&(v<119)
    fill=green[:,53:62,60:100].mean(axis=(1,2))
    outer=green[:,50:65,56:104].mean(axis=(1,2))
    glyphs=(y[:,106:124,120:200]>160).mean(axis=(1,2))
    return (fill>.64)&(fill-outer>.19)&(glyphs>.009)&(glyphs<.28)


def hud_tiles(frames):
    # Dark HUD with light text distributed across a strip. Exclude top-right feed
    # and centre crosshair. Keep only binary tile occupancy for temporal checks.
    masks=[]
    for top in (48,108,136,152):
        row=frames[:,top:top+20,64:256].reshape(len(frames),20,12,16)
        ink=(row>178).sum(axis=(1,3))
        backdrop=(row<77).sum(axis=(1,3))
        masks.append((ink>=3)&(ink<=105)&(backdrop>=174))
    return np.stack(masks,axis=1)


def edge_echo(luma):
    """Look for a second displaced copy of edges across several image regions."""
    # Opposite edges at a wall and a single repeated texture are poor evidence.
    g=np.diff(luma.astype(np.float32),axis=2)
    g=np.where(np.abs(g)>14,g,0)
    bands=np.array_split(g,4,axis=1)
    scores=[]
    for band in bands:
        norm=np.maximum(1,np.sum(band*band,axis=(1,2)))
        scores.append(np.stack([np.sum(band[:,:,d:]*band[:,:,:-d],axis=(1,2))/norm
                                for d in range(2,13)],axis=1))
    curves=np.median(np.stack(scores),axis=0)
    return np.max(curves[:,1:-1]-.5*(curves[:,:-2]+curves[:,2:]),axis=1)


def frame_stats(z,first,rate,previous):
    y=z[:,:57600].reshape(-1,180,320)
    u,v=z[:,57600:].reshape(-1,2,90,160).transpose(1,0,2,3)
    small=y[:,::2,::2].astype(np.int16)
    d=np.abs(np.diff(small,axis=0,prepend=small[:1] if previous is None else previous))
    full=dict(mad=d.mean(axis=(1,2)),luma=small.mean(axis=(1,2)),
              dark=(small<=21).mean(axis=(1,2)),bright=(small>=230).mean(axis=(1,2)),
              panel=panels(y,u,v))
    # 24 samples per second expressed in original frame indices.
    use=np.arange(first,first+len(y))%(rate//24)==0
    a=y[use,32:148,48:272].astype(np.int16)
    lap=4*a[:,1:-1,1:-1]-a[:,2:,1:-1]-a[:,:-2,1:-1]-a[:,1:-1,2:]-a[:,1:-1,:-2]
    chroma=np.hypot(u[use].astype(np.float32)-128,v[use].astype(np.float32)-128)
    detail=dict(echo=edge_echo(a),frame=first+np.flatnonzero(use),sharp=lap.var(axis=(1,2)),hud=hud_tiles(y[use]),
                gradient=np.abs(np.diff(a,axis=2)).mean(axis=(1,2)),
                chroma=chroma.mean(axis=(1,2)))
    return {**full,**detail},small[-1:].copy()


def video(media,path,rate,total):
    cmd=[media/"ffmpeg.exe","-nostdin","-v","error","-xerror","-threads","5","-i",path,
         "-map","0:v:0","-an","-filter_threads","2","-vf","scale=320:180:flags=area:out_range=tv",
         "-fps_mode","passthrough","-pix_fmt","yuv420p","-f","rawvideo","-"]
    rows=[]
    previous=None
    count=0
    size=320*180*3//2
    with tempfile.TemporaryFile() as err, sp.Popen(cmd,stdout=sp.PIPE,stderr=err) as pipe:
        try:
            while data:=pipe.stdout.read(48*size):
                require(len(data)%size==0,"视频解码出现残帧")
                z=np.frombuffer(data,np.uint8).reshape(-1,size)
                row,previous=frame_stats(z,count,rate,previous)
                rows.append(row)
                count+=len(z)
                require(count<=total,"解码帧数超过记录")
            if pipe.wait(timeout=30):
                err.seek(0)
                raise ValueError("原片解码错误 "+err.read(200).decode("utf-8","replace"))
        finally:
            if pipe.poll() is None:
                pipe.kill()
    require(count==total and count>0,"视频未完整解码")
    return {k:np.concatenate([r[k] for r in rows]) for k in rows[0]}


def pcm_stats(pcm,rate=48000):
    # Native-rate 10 ms windows. Do not mistake resampling overshoot for clipping.
    n=rate//100
    require(n>0 and rate%100==0 and len(pcm)>=n and np.isfinite(pcm).all(),"音频无有效采样")
    if len(pcm)%n:
        pcm=np.pad(pcm,((0,n-len(pcm)%n),(0,0)))
    a=pcm.reshape(-1,n,2)
    peak=np.abs(a)
    flat=peak>=.9999
    # Analyse each stereo channel separately. Limit FFT scratch space to one second.
    window=np.hanning(n).astype(np.float32)[None,:,None]
    bands=[]
    for pos in range(0,len(a),100):
        power=np.abs(np.fft.rfft(a[pos:pos+100]*window,axis=1))**2
        bands.append(power[:,80:].sum(axis=(1,2))/np.maximum(power.sum(axis=(1,2)),1.e-16))
    return dict(rms=np.sqrt((a*a).mean(axis=(1,2))),peak=peak.max(axis=(1,2)),
                clipped=flat.sum(axis=1).max(axis=1),high_band=np.concatenate(bands),
                step=np.abs(np.diff(pcm,axis=0,prepend=pcm[:1])).reshape(a.shape).max(axis=(1,2)))


def sound(media,audio,hz):
    data=sp.check_output([media/"ffmpeg.exe","-nostdin","-v","error","-xerror","-i",audio,
                          "-map","0:a:0","-ac","2","-f","f32le","-"],timeout=120)
    pcm=np.frombuffer(data,"<f4").reshape(-1,2)
    return dict(audio_rate=hz,samples=len(pcm),audio=pcm_stats(pcm,hz))


def scan(media,folder):
    from edit import info
    path,audio=folder/"video.mp4",folder/"audio.wav"
    vs=[s for s in info(media,path) if s["codec_type"]=="video"]
    au=[s for s in info(media,audio) if s["codec_type"]=="audio"]
    require(len(vs)==len(au)==1,"需要一条视频轨和一条独立原声")
    s=vs[0]
    rate=Fraction(s["avg_frame_rate"])
    require((s["width"],s["height"])==(1920,1080) and rate in (240,480)
            and Fraction(s["r_frame_rate"])==rate,"原片规格应为 1080p、240 或 480 fps")
    require(int(au[0]["channels"])==2,"原声需要双声道")
    fps,total=int(rate),int(s["nb_frames"])
    require(0<total<=fps*120 and 0<float(au[0]["duration"])<=121,"原片或原声超出两分钟单条采集范围")
    breaks=packet_clock(media,path,s)
    pts_start=float(s.get("start_time",0))
    rows=video(media,path,fps,total)
    return dict(fps=fps,total=total,breaks=breaks,offset=pts_start,video=rows,
                **sound(media,audio,int(au[0]["sample_rate"])))
