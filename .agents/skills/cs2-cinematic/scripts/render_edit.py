"""Portable renderer. All intermediate files live inside this export's temporary directory."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import re
import wave
import sys

import numpy as np
from cutlist import require
from edit import info,save
from finish import is_flight

HERE=Path(__file__).resolve().parent


def pipeline(commands):
    processes=[]
    try:
        for i,cmd in enumerate(commands):
            prev=processes[-1].stdout if processes else None
            p=sp.Popen(cmd,stdin=prev,stdout=sp.PIPE if i+1<len(commands) else None)
            if prev:
                prev.close()
            processes.append(p)
        for p in reversed(processes):
            require(p.wait(timeout=1200)==0,"素材采样、叠层或编码失败。")
    finally:
        for p in processes:
            if p.poll() is None:
                p.kill()
                p.wait()


def compile_tools(work,names):
    csc=Path(os.environ["SystemRoot"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    require(csc.is_file(),"缺少 Windows .NET Framework 4.x 64 位编译器。")
    for name in names:
        sp.run([csc,"/nologo","/optimize+","/platform:x64","/unsafe",
                "/out:"+str(work/(name+".exe")),HERE/(name+".cs")],check=True,timeout=45)


def plate(media,work,ic,probe=False):
    i,c=ic
    ff=media/"ffmpeg.exe"
    clock=work/("%03d.txt"%i)
    clock.write_text("\n".join(format(x,".10f") for x in c["edges"]),encoding="ascii")
    src=Path(c["path"])/"video.mp4"
    require(re.fullmatch("[a-z_]{1,32}",c["kind"]),"镜头类型无效。")
    out=work/("%03d.mp4"%i)
    flight=is_flight(c["kind"],c.get("post"))
    # The wider POV matches expose the same small replay label as first person.
    # Keep legacy footage repair until the *raw* take was checked for the TrueView row.
    repair=(c["kind"]=="pov" or flight) and c.get("trueview_hidden") is not True
    opt=["-vf","delogo=x=1751:y=7:w=163:h=24"] if repair else []
    pre=[ff,"-v","error","-xerror","-ss",str(c["first"]/c["fps"]),"-threads","4","-i",src,
         "-frames:v",str(c["count"]),*opt,"-an","-pix_fmt","yuv420p","-f","rawvideo","-"]
    pop=next(iter(c["moments"].values()),-1) if c["kind"]=="flash_low" else -1
    impacts=[] if pop>=0 else [str(v) for v in c["moments"].values()]
    mode=[] if "focus" in c else ["--base"]
    shutter=c.get("post",{}).get("shutter",270)
    sampler=[work/"Sample.exe",c["kind"],str(pop),clock,*mode,"--shutter="+str(shutter),*impacts]
    enc=[ff,"-v","error","-xerror","-f","rawvideo","-pix_fmt","yuv420p","-s","1920x1080",
         "-r","120","-i","-","-c:v","libx264","-threads","5","-qp","0","-preset","ultrafast",out]
    steps=[pre,sampler]
    if "focus" in c:
        data={key:c[key] for key in ("kind","n","focus","moments")}
        if flight:
            data["flight"]=True
        if probe:
            data["probe"]=True
        if "sequence" in c:
            data.update(sequence=c["sequence"],vectors=c["rhythm"]["vectors"])
        # A long turning shot can exceed the Windows command-line length.
        params=work/("%03d.lens.json"%i)
        params.write_text(json.dumps(data,allow_nan=False),encoding="utf-8")
        steps.append([sys.executable,"-I","-B","-X","utf8",HERE/"finish.py","--params",params])
    pipeline([*steps,enc])
    require(int(info(media,out)[0]["nb_frames"])==c["n"],"中间素材帧数不匹配。")
    measured,angle,consumed=map(int,Path(str(clock)+".sample").read_text(encoding="utf8").split())
    require(measured==c["n"] and angle==shutter and 0<consumed<=c["count"],"采样记录与帧数或快门不一致。")
    receipt=dict(sampled=measured,shutter=angle,read=consumed,frames=0,motion=[],probes=[])
    if "focus" in c:
        receipt.update(json.loads(Path(str(params)+".done").read_text(encoding="utf8")))
        require(receipt["frames"]==c["n"] and receipt["motion"]==data.get("vectors",[]),
                "实际精修或方向模糊处理记录不匹配。")
    print("已合成",i+1,c["shot"],c["n"],"帧",flush=True)
    return receipt


def proof(media,dest,report):
    """Inspect the same shutter samples before and after finishing, before titles."""
    from html import escape
    frame_size=1920*1080*3//2
    ff=media/"ffmpeg.exe"
    rows=[]
    with tempfile.TemporaryDirectory(prefix="proof-",dir=dest) as td:
        work=Path(td)
        compile_tools(work,["Sample"])
        for i,c in enumerate(report["clips"]):
            base=c.copy()
            del base["focus"]
            frames=sorted(set(c["moments"].values()) or {int(.21*c["n"]),int(.80*c["n"])})
            expr="+".join("eq(n,%d)"%n for n in frames)
            # Both variants start at the source. Applying the lens to A would crop twice.
            variants={}
            for label,clip in (("A",base),("B",c)):
                plate(media,work,(i,clip))
                path=work/("%03d.mp4"%i)
                seq=sp.check_output([ff,"-v","error","-xerror","-i",path,
                    "-vf","select='"+expr+"'","-vsync","0","-pix_fmt","yuv420p","-f","rawvideo","-"],timeout=180)
                require(len(seq)==len(frames)*frame_size,"对照帧不完整。")
                variants[label]=seq
                path.unlink()
            for j,n in enumerate(frames):
                pair=[]
                for label,seq in variants.items():
                    data=seq[j*frame_size:(j+1)*frame_size]
                    path=dest/("%02d-%04d-%s.png"%(i+1,n,label))
                    sp.run([ff,"-v","error","-xerror","-f","rawvideo","-pix_fmt","yuv420p",
                        "-s","1920x1080","-i","-","-frames:v","1","-update","1",path],
                        input=data,timeout=40,check=True)
                    pair.append('<a href="'+path.name+'"><img loading="lazy" src="'+path.name+'"></a>')
                rows.append("<h3>%s · %s · %.2f s</h3><div>%s</div>"%(
                    escape(c["shot"]),escape(c["title"]),(c["a"]+n)/120,"".join(pair)))

    page="""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>CS2 · 同帧精修对照</title><style>body{background:#101518;color:#edf5f4;font:16px system-ui;max-width:1800px;margin:auto;padding:3vw}
    div{display:grid;grid-template-columns:1fr 1fr;gap:8px}img{width:100%}h3{font-size:16px;margin:30px 0 8px}p{color:#ade2c7}
    header{position:sticky;top:0;background:#101518;padding:12px 0}b{text-align:center}</style>
    <h1>同一镜头，两种后期</h1><p>点击查看原尺寸。取自同一原片、同一帧，均未叠加动画、最终锐化及投稿压缩。静帧只用于比较光影和对焦。</p>
    <header><div><b>A　基础调色</b><b>B　逐镜精修试样</b></div></header>"""
    (dest/"proof.html").write_text(page+"".join(rows)+"</html>",encoding="utf8")


def layer(media,work,entry,args):
    if entry["kind"] in ("clutch","multikill"):
        multi=entry["kind"]=="multikill"
        width,height,total=960,540,240 if multi else 384
        cmd=[work/"Titles.exe","K" if multi else "V",entry["text"][0 if multi else -1]]
        if not multi and getattr(args,"beats",None):
            cmd.extend(map(str,args.beats))
    else:
        width,height,total=640,272,600
        title=entry["text"].strip()
        require(0<len(title)<=64 and title.isprintable(),"卡面 ID 无效。")
        cmd=[work/"Card.exe",title,args.card_color]
        if args.logo:
            p=args.logo.resolve()
            require(p.is_file() and p.suffix.lower()==".png" and p.stat().st_size<=16000000,
                    "请提供本地 PNG 队标。")
            cmd.append(p)
        else:
            cmd.append("")
        cmd.append(getattr(args,"card_style","classic"))
        if getattr(args,"phases",None):
            cmd.extend(map(str,args.phases))
    if entry["kind"]=="card" and args.card_layer:
        path=args.card_layer.resolve()
    else:
        path=work/(entry["kind"]+".mov")
        encoder=[media/"ffmpeg.exe","-v","error","-f","rawvideo","-pixel_format","bgra",
                 "-video_size",f"{width}x{height}","-framerate","120","-i","pipe:0",
                 "-an","-c:v","qtrle",path]
        pipeline([cmd,encoder])
    v=next(s for s in info(media,path) if s["codec_type"]=="video")
    require((v["width"],v["height"],int(v["nb_frames"]))==(width,height,total)
            and Fraction(v["avg_frame_rate"])==120 and v["pix_fmt"] in ("argb","rgba","bgra","yuva444p10le"),
            "动画规格或透明通道不匹配。")
    return path


def stretch(inp,edges,n):
    # 48 kHz stereo. Anchor 20 ms hops to the same source-time map as the shutter.
    # Overlap matching is stereo-linked, within 4 ms of the desired position.
    if len(inp)==n and np.max(np.abs(edges-np.arange(len(edges))*400))<.1:return inp
    h=960
    size=(math.ceil(n/h)+2)*h
    out=np.zeros((size,2),np.float32)
    w=(.5-.5*np.cos(np.pi*np.arange(h)/h)).astype(np.float32)[:,None]
    pad=h+240
    buf=np.pad(inp,((pad,pad),(0,0)),mode='reflect')
    mono=buf.mean(axis=1)
    for j in range(0,size-h,h):
        ix=round(np.interp(min(n,j)/400,np.arange(len(edges)),edges))+pad-h
        if j:
            prev=out[j:j+h].mean(axis=1)
            zone=mono[ix-192:ix+h+192]
            corr=np.correlate(zone,prev,'valid')
            e=np.cumsum(np.r_[0.,zone**2])
            power=np.maximum(e[h:]-e[:-h],0.)
            score=corr/(1e-5+np.sqrt(power*np.dot(prev,prev)))
            ix+=int(np.argmax(score-.12*np.linspace(-1,1,len(score))**2))-192
            out[j:j+h]=out[j:j+h]*(1-w)+buf[ix:ix+h]*w
        else:out[:h]=buf[ix:ix+h]
        out[j+h:j+2*h]=buf[ix+h:ix+2*h]
    return out[h:h+n]


def audio(media,work,report):
    chunks=[]
    from native_audio import contiguous, group_track, duck_replays
    native=report.get("rhythm",{}).get("audio")=="native-pcm"
    groups=contiguous(report["clips"]) if native else [[c] for c in report["clips"]]
    audit=[]
    for i,group in enumerate(groups):
        c=group[0]
        audio=Path(c["path"])/"audio.wav"
        samples=round(sum(v["count"] for v in group)*48000/c["fps"])
        pcm=sp.check_output([media/"ffmpeg.exe","-v","error","-xerror","-ss",str(c["first"]/c["fps"]),
                             "-i",audio,"-t",str(samples/48000),"-ar","48000","-ac","2","-f","f32le","-"],timeout=60)
        src=np.frombuffer(pcm,"<f4").reshape(-1,2)
        require(len(src)>0 and abs(len(src)-samples)<=7200,"原声时长与剪辑区间不一致。")
        if len(src)<samples:
            src=np.pad(src,((0,samples-len(src)),(0,0)))
        if native:
            part,log=group_track(src[:samples],group,terminal=i==len(groups)-1)
            audit.append(log)
        else:
            edges=np.asarray(c["edges"])*48000/c["fps"]
            part=stretch(src[:samples],edges,c["n"]*400).copy()
        # Keep the signal continuous across neighbouring cuts from the same take.
        previous=groups[i-1][-1] if i else None
        if (previous and previous.get("section")==c.get("section") and previous["path"]==c["path"]
                and previous["first"]+previous["count"]==c["first"]):
            pad=96
            before=chunks[-1][-pad:].copy()
            after=part[:pad].copy()
            center=.5*(before[-1]+after[0])
            ramp=np.linspace(0,1,pad)[:,None]**3
            chunks[-1][-pad:]=before*(1-ramp)+center*ramp
            part[:pad]=after*(1-ramp[::-1])+center*ramp[::-1]
        else:
            ramp=np.sin(np.linspace(0,np.pi/2,160))[:,None]
            part[:160]*=ramp
            if chunks:
                chunks[-1][-160:]*=ramp[::-1]
        chunks.append(part)
    if native:
        duck_replays(groups,chunks,audit)
    track=np.concatenate(chunks)
    if "storyboard" in report:
        from native_audio import apply_levels, room_tone
        def read_room(c,seconds,n):
            pcm=sp.check_output([media/"ffmpeg.exe","-v","error","-xerror","-ss",str(seconds),
                                 "-i",Path(c["path"])/"audio.wav","-t",str(n/48000),"-ar","48000",
                                 "-ac","2","-f","f32le","-"],timeout=60)
            return np.frombuffer(pcm,"<f4").reshape(-1,2)
        if native:
            room_tone(track,report["clips"],audit,read_room)
        apply_levels(track,report["clips"],audit)
    release=min(len(track),11200)
    if native:
        last=max((row["start_frame"]*400+e["sound_sample"] for row in audit
                  for e in row["events"]),default=-4800)
        release=min(release,max(160,len(track)-last-4800))
    track[-release:]*=np.linspace(1,0,release)[:,None]
    peak=float(np.max(np.abs(track)))
    require(len(track)==report["frames"]*400 and peak>.0001,"音轨为空或不同步。")
    track*=min(1,.89/peak)
    with wave.open(str(work/"sound.wav"),"wb") as f:
        f.setparams((2,2,48000,0,"NONE",""))
        f.writeframes(np.rint(track*32767).astype("<i2").tobytes())
    if native:
        save(work/"sync.json",dict(sample_rate=48000,groups=audit,
             note="tick 为事件映射，reviewed 为复看标记，均需回听成片，不含播放设备延迟。"))


def overlays(media,work,entries,args,inputs,fx,first=2,offset=0,layers=None):
    for i,entry in enumerate(entries):
        path=layers[i] if layers is not None else work/(entry["kind"]+".mov")
        if layers is None and (not path.exists() or (entry["kind"]=="card" and args.card_layer)):
            path=layer(media,work,entry,args)
        inputs+=["-i",path]
        n,at=entry["n"],entry["start"]
        is_card=entry["kind"]=="card"
        selector="select='lt(n,132)*lt(mod(n,3),2)+between(n,132,213)+gte(n,544)'," if is_card else ""
        source=226 if is_card else 240 if entry["kind"]=="multikill" else 384
        if is_card and (entry["style"].get("phases") if layers is not None else getattr(args,"phases",None)):
            selector,source="",600
        # Rescale only the overlay time. Do not hold a title on top of later scenes.
        skip=max(0,offset-at)
        fx.append(f"[{i+first}:v]{selector}settb=1/120,setpts=N*{n}/{source},fps=120,trim=start_frame={skip}:end_frame={n},"
                  f"format=rgba,gblur=sigma=.42:steps=2,colorchannelmixer=aa=.93,settb=1/120,setpts=N+{max(0,at-offset)}[t{i}]")
        if is_card:
            fx.append(f"[v{i}][t{i}]overlay=0:808:eof_action=pass:repeatlast=0[v{i+1}]")
        else:
            fx.extend([f"[t{i}]split[txt][mask]",
                       "[mask]colorchannelmixer=rr=0:gg=0:bb=0:aa=.62,gblur=sigma=10:steps=2[shade]",
                       f"[v{i}][shade]overlay=480:276:eof_action=pass:repeatlast=0[shadowed]",
                       f"[shadowed][txt]overlay=480:270:eof_action=pass:repeatlast=0[v{i+1}]"])
def combine(media,dest,work,report,args,receipts):
    listing=work/"plates.ffconcat"
    listing.write_text("ffconcat version 1.0\n"+"".join(
        "file '%03d.mp4'\nduration %.10f\n"%(i,c["n"]/120) for i,c in enumerate(report["clips"])),encoding="ascii")
    frames=report["frames"]
    fade=min(30,report["clips"][-1]["n"]//4)
    inputs=["-f","concat","-safe","1","-i",listing.name,"-i","sound.wav"]
    fx=[f"[0:v]settb=1/120,setpts=N,setsar=1,unsharp=5:5:0.30:3:3:0,fade=t=out:s={frames-fade}:n={max(1,fade-1)}[v0]"]
    overlays(media,work,report["overlays"],args,inputs,fx)
    fx.append(f"[v{len(report['overlays'])}]"+BT709+"[delivery]")
    out=work/"final.mp4"
    sp.run([media/"ffmpeg.exe","-v","error","-xerror",*inputs,"-filter_complex_threads","7",
            "-filter_complex",";".join(fx),"-map","[delivery]","-map","1:a:0",
            "-c:v","libx264","-threads","16","-preset","fast","-crf","13","-g","240",
            "-pix_fmt","yuv420p","-r","120","-c:a","aac","-b:a","320k",*DELIVERY,"-movflags","+faststart",out],
            cwd=work,check=True,timeout=3600)
    qc=verify(media,out,report)
    if report.get("rhythm"):
        audit=json.loads((work/"sync.json").read_text(encoding="utf-8-sig"))
        events=[e for group in audit["groups"] for e in group["events"]]
        qc["rhythm"]=dict(report["rhythm"],fire_events=sum(e.get("primary",False) for e in events),
                          rendered_motion_frames=sum(len(s["motion"]) for s in receipts),
                          finished_frames=sum(s["frames"] for s in receipts),
                          repeated_fire_ducked=sum(e.get("primary") is False and
                                                   e.get("replay_audio")!="perspective" for e in events),
                          mapping_max_ms=max((abs(e["error_ms"]) for e in events),default=0))
        perspective=sum(e.get("replay_audio")=="perspective" for e in events)
        if perspective:
            qc["rhythm"]["repeated_fire_perspective"]=perspective
        save(dest/"sync.json",audit)
    qc["finish"]=report.get("finish","base")
    if "quality_profile" in report:
        qc["quality_profile"]=report["quality_profile"]
    out.rename(dest/"highlight.mp4")
    if "storyboard" in report:
        import storyboard, media_check
        qc["binding"]=dict(storyboard=report["storyboard"]["digest"],
                           timeline=storyboard.digest(json.loads(json.dumps(report,allow_nan=False))),
                           movie=media_check.file_digest(dest/"highlight.mp4"))
    save(dest/"qc.json",qc)


BT709="setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
DELIVERY=["-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709",
          "-color_range","tv","-movie_timescale","48000"]


def verify(media,out,report,size=(1920,1080)):
    streams=info(media,out)
    v=next(s for s in streams if s["codec_type"]=="video")
    a=next(s for s in streams if s["codec_type"]=="audio")
    require(all(v.get(k)=="bt709" for k in ("color_space","color_transfer","color_primaries"))
            and v.get("color_range")=="tv" and v["pix_fmt"] in ("yuv420p","yuv420p10le")
            and a.get("codec_name")=="aac" and a.get("channels")==2,
            "交付文件规格异常 "+str([v.get(k) for k in ("color_space","color_transfer","color_primaries",
             "color_range","pix_fmt")]+[a.get("codec_name"),a.get("channels")]))
    require((v["width"],v["height"],int(v["nb_frames"]))==(*size,report["frames"]) and
            Fraction(v["avg_frame_rate"])==Fraction(v["r_frame_rate"])==120,"输出画幅、帧率或帧数异常。")
    require(abs(float(a["duration"])-report["frames"]/120)<=1/120 and a["sample_rate"]=="48000",
            "输出音画时长误差超过一帧。")
    # Decode the whole file. Frame PTS must form a constant-rate grid.
    times=sp.check_output([media/"ffprobe.exe","-v","error","-select_streams","v","-show_entries",
                           "packet=pts","-of","csv=p=0",out],timeout=120)
    pts=sorted(int(x) for x in times.splitlines() if x)
    scale=Fraction(v["time_base"])
    require(len(pts)==report["frames"] and all((p-pts[0])*scale==Fraction(i,120)
            for i,p in enumerate(pts)),"输出存在时间戳跳变。")
    sp.run([media/"ffmpeg.exe","-v","error","-xerror","-i",out,"-map","0:v","-map","0:a",
            "-f","null","-"],check=True,timeout=1200)
    return dict(frames=len(pts),cfr=120,size=list(size),video_seconds=float(v["duration"]),
                audio_seconds=float(a["duration"]),audio_rate=48000,shutter=report.get("shutter",270),
                color="bt709/tv",pixel_format=v["pix_fmt"],decode="pass",kills=report["kills"],clips=len(report["clips"]))


def render(media,dest,report,args):
    if report.get("finish")=="opencl-1":
        require(all("focus" in clip for clip in report["clips"]),"缺少镜头精修配置。")
        try:
            sp.run([sys.executable,"-I","-B","-X","utf8",HERE/"finish.py","--check"],check=True,timeout=60)
        except (OSError,sp.SubprocessError) as exc:
            raise ValueError("OpenCL 精修预检失败，请检查显卡驱动。如需基础调色，请明确选择 --base。") from exc
    require(shutil.disk_usage(dest).free>report["frames"]*3600000+1024**3,"中间无损片段空间不足。")
    with tempfile.TemporaryDirectory(prefix="render-",dir=dest) as td:
        work=Path(td)
        compile_tools(work,["Sample","Titles","Card"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            receipts=list(pool.map(lambda pair:plate(media,work,pair),enumerate(report["clips"])))
        print("正在合成原声与动画。",flush=True)
        audio(media,work,report)
        combine(media,dest,work,report,args,receipts)
