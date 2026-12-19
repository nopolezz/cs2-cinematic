"""Read-only media cross-check. Only use source paths from a fresh local assembly."""
from pathlib import Path
import hashlib
import json
import subprocess as sp
import tempfile
import wave

import numpy as np

from cutlist import require


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def frames(media, path, rate, positions):
    # Reduce before comparison. Positions are display frames, including B frames.
    pos = sorted(set(positions))
    first = pos[0]
    select = "+".join(f"eq(n,{f-first})" for f in pos)
    cmd = [media/"ffmpeg.exe","-v","error","-xerror","-ss",f"{first/rate:.9f}",
           "-threads","4","-i",path,"-an","-vf",f"select='{select}',scale=128:72:flags=area,format=gray",
           "-fps_mode","passthrough","-frames:v",str(len(pos)),"-f","rawvideo","-"]
    data = sp.check_output(cmd, timeout=300)
    require(len(data)==len(pos)*128*72, "画面抽样不完整。")
    return dict(zip(pos,np.frombuffer(data,np.uint8).reshape(-1,72,128)))


def correlation(x, y):
    x = x.astype(np.float64)
    y = y.astype(np.float64)
    x -= x.mean()
    y -= y.mean()
    d = np.sqrt((x*x).sum()*(y*y).sum())
    return round(float((x*y).sum()/d),5) if d else 0.


def similarity(src, dst, layers):
    # Allow the finishing pass's central push and crop, excluding graphic regions.
    y,x = np.mgrid[4:68:2,4:124:2]
    keep = np.ones_like(x,dtype=bool)
    for kind in layers:
        if kind=="card":
            keep &= (x>44)|(y<52)
        else:
            keep &= (x<30)|(x>98)|(y<16)|(y>56)
    x,y=x[keep],y[keep]
    values=dst[y,x]
    return max(correlation(src[np.rint((y-35.5)/z+35.5+dy).astype(int),
                               np.rint((x-63.5)/z+63.5).astype(int)],values)
               for z in (1,1.035,1.07,1.105,1.14,1.18) for dy in (0,1))


def pictures(media, movie, expected):
    positions = {}
    targets = {}
    for i,c in enumerate(expected["clips"]):
        path = Path(c["path"])/"video.mp4"
        for n in sorted({c["n"]//2, *c["moments"].values()}):
            idx = c["a"]+n
            at = c["first"]+int((c["edges"][n]+c["edges"][n+1])/2)
            positions.setdefault((path,c["fps"]),[]).append(at)
            targets[idx] = (i,c["shot"],path,at)
    final=frames(media,movie,120,targets)
    refs={p:frames(media,p,r,idx) for (p,r),idx in positions.items()}
    rows=[]
    for f,(i,sid,p,at) in targets.items():
        layers=[o["kind"] for o in expected["overlays"] if o["start"]<=f<o["start"]+o["n"]]
        score=similarity(refs[p][at],final[f],layers)
        rows.append(dict(clip=i+1,shot=sid,frame=f,source_frame=at,similarity=score,layers=layers))
    return rows


def pcm_match(a,b):
    # Do not search for an offset. An apparently similar but late burst must be flagged.
    a,b=a.astype(np.float64),b.astype(np.float64)
    energy=float((a*a).sum())
    if energy < a.size*1.e-8:
        return None if float((b*b).mean())<1.e-7 else 0.
    return round(float(1.-np.sqrt(((a-b)**2).sum()/energy)),5)


def sound(media, movie, expected, work):
    import render_edit
    render_edit.audio(media,work,expected)
    log=json.loads((work/"sync.json").read_text(encoding="utf-8-sig"))
    with wave.open(str(work/"sound.wav")) as w:
        require(w.getparams()[:4]==(2,2,48000,expected["frames"]*400),"原声样本数异常。")
        ref=np.frombuffer(w.readframes(w.getnframes()),"<i2").reshape(-1,2)/32768.
    data=sp.check_output([media/"ffmpeg.exe","-v","error","-xerror","-i",movie,
                          "-map","0:a:0","-ar","48000","-ac","2","-f","f32le","-"],timeout=180)
    actual=np.frombuffer(data,"<f4").reshape(-1,2)
    require(len(ref)-400<=len(actual)<=len(ref)+1024 and np.isfinite(actual).all(),"成片解码音轨长度异常。")
    n=min(len(actual),len(ref))
    rows=[]
    for group in log["groups"]:
        for e in group["events"]:
            if e.get("primary") is not True and e.get("replay_audio")!="perspective":
                continue
            at=group["start_frame"]*400+e["sound_sample"]
            a,b=max(0,at-1152),min(n,at+2496)
            require(a<b,"开火事件不在原声内。")
            rows.append(dict(tick=e["tick"],frame=at//400,score=pcm_match(ref[a:b],actual[a:b])))
    return dict(samples=n,score=pcm_match(ref[:n],actual[:n]),fire=rows),log


def graphics(media,movie,expected,dest):
    # A human verifies the actual visible name, team mark and title on this crop.
    samples=[]
    for j,cue in enumerate(expected["overlays"]):
        n=cue["start"]+cue["n"]//2
        card=cue["kind"]=="card"
        vf="crop=640:272:0:808" if card else "crop=960:540:480:270,scale=640:360"
        file=f"overlay-{j}-{n}.png"
        sp.run([media/"ffmpeg.exe","-nostdin","-n","-v","error","-xerror","-ss",str(n/120),
                "-i",movie,"-frames:v","1","-vf",vf,dest/file],check=True,timeout=60)
        require((dest/file).stat().st_size>0,"包装截图为空。")
        samples.append(dict(file=file,frame=n,expected=cue["text"]))
    return samples


def track_offset(streams):
    video=[s for s in streams if s["codec_type"]=="video"]
    audio=[s for s in streams if s["codec_type"]=="audio"]
    require(len(video)==len(audio)==1 and audio[0]["channels"]==2,"需要单视频轨和一条立体声原声。")
    delta=float(audio[0]["start_time"])-float(video[0]["start_time"])
    require(abs(delta)<1/120,"音画轨道起点偏移达到一帧。")
    return round(1000*delta,4)


def inspect_media(media, folder, expected, dest):
    import render_edit
    movie=folder/"highlight.mp4"
    offset=track_offset(render_edit.info(media,movie))
    verified=render_edit.verify(media,movie,expected)
    visual=pictures(media,movie,expected)
    with tempfile.TemporaryDirectory(dir=dest) as td:
        audio,log=sound(media,movie,expected,Path(td))
    return dict(sha256=file_digest(movie),decoded=verified["frames"],pictures=visual,audio=audio,offset_ms=offset,
                overlays=graphics(media,movie,expected,dest)),log
