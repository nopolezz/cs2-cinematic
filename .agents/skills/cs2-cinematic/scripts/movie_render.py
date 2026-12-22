"""Recoverable high-frame-rate picture assembly and independent native-rate mix."""
from __future__ import annotations

from pathlib import Path
import subprocess as sp
import tempfile
import time
from types import SimpleNamespace
import wave

import numpy as np

from cutlist import require
from media_check import file_digest
import movie_cache as cache
from movie_timeline import FPS, SR, STEP
import render_edit as renderer
from setup_env import checked
from storyboard import digest, read


def engine(media):
    base = Path(__file__).resolve().parent
    def stamp(*names):
        return [file_digest(base/name) for name in names]
    sampler = digest(stamp("Sample.cs","finish.py","finish.cl","render_edit.py") +
                     [file_digest(media/"ffmpeg.exe")])
    join = digest(stamp("Card.cs","Titles.cs","movie_render.py"))
    return sampler, join, file_digest(base/"native_audio.py")


def keys(report, implementation, size):
    sampler, join, audio = implementation
    clips = report["clips"]
    plates = [cache.plate_key(c,sampler) for c in clips]
    visual = digest([join,plates,report["cuts"],report["overlays"],report["kills"],report.get("end_frames",30)])
    native = digest([audio,[[c["shot"],c["fingerprints"]["audio"],c["source"],c["fps"],
                            c["first"],c["count"],c["lo"],c["hi"],c["origin"],c["edges"],
                            c["hits"],c["rhythm"]["events"],c["rhythm"]["guards"],c["post"]]
                           for c in clips]])
    return plates, digest([visual,size]), digest([visual,native,report["mix"],report["sections"]])


def soundtrack(media,music,m,n):
    """Switch on a sample clock. Incoming phrase starts at the beginning of the overlap."""
    starts=[dict(at=0,source=m["offset"],overlap=0),*m.get("phrases",[])]
    result=np.zeros((n,2),np.float32)
    for item,nxt in zip(starts,starts[1:]+[dict(at=n,overlap=0)]):
        a,pos,fade=item["at"],item["source"],item["overlap"]
        b=nxt["at"]+nxt["overlap"]
        filt=f"aresample=48000,atrim=start_sample={pos}:end_sample={pos+b-a}"
        pcm=sp.check_output([media/"ffmpeg.exe","-nostdin","-v","error","-xerror","-i",music,
                             "-map","0:a:0","-af",filt,"-ac","2","-f","f32le","-"],timeout=240)
        part=np.frombuffer(pcm,"<f4").reshape(-1,2)
        require(b-a-(STEP if b==n else 0)<=len(part)<=b-a and len(part)>=max(fade,1)
                and np.isfinite(part).all(),"配乐乐句长度不足，请调整编排，保留完整交火。")
        if fade:
            w=np.sin(np.linspace(0,np.pi/2,fade))[:,None]**2
            result[a:a+fade]=result[a:a+fade]*(1-w)+part[:fade]*w
        result[a+fade:a+len(part)]=part[fade:]
    require(np.max(np.abs(result))>.00001,"配乐为空。")
    return result[:a+len(part)]


def mix(media,work,r,music):
    renderer.audio(media,work,r)
    log = read(work/"sync.json")
    events = [(g["start_frame"]*STEP+e["sound_sample"],e) for g in log["groups"] for e in g["events"]]
    gun = [t for t,e in events if e.get("primary")]
    err = max((abs(e["error_ms"]) for _,e in events),default=0)
    require(err <= (STEP/2+1)/48+.0001, "声音事件偏移超过半帧。")
    with wave.open(str(work/"sound.wav"),"rb") as f:
        track = np.frombuffer(f.readframes(f.getnframes()),"<i2").reshape(-1,2).astype(np.float32)/32768
    n = len(track)
    require(n==r["samples"],"音轨总样本数不符。")
    m = r["mix"]
    track *= 10**(m["game_db"]/20)
    if music:
        bg=soundtrack(media,music,m,n)
        level = np.ones(n,dtype=np.float32)
        for t in gun:
            a,b = max(0,t-1920), min(n,t+9120)
            x = np.arange(a,b)-t
            weight = np.minimum(1,np.minimum((x+1920)/1920,(9120-x)/6480))
            level[a:b] = np.minimum(level[a:b],1-.23*np.sin(weight*np.pi/2)**2)
        fade = min(len(bg)//3,round(m.get("fade_ms",240)*48))
        level[len(bg)-fade:len(bg)] *= np.linspace(1,0,fade)
        level[:min(n,480)] *= np.linspace(0,1,min(n,480))
        level *= 10**(m["music_db"]/20)
        track[:len(bg)] += bg*level[:len(bg),None]
    peak = float(np.max(np.abs(track)))
    require(np.isfinite(peak) and peak>.00001,"合成音轨无效。")
    track *= min(1,.87/peak)
    with wave.open(str(work/"mix.wav"),"wb") as f:
        f.setparams((2,3,SR,0,"NONE",""))
        f.writeframes(np.rint(track*8388607).astype("<i4").view(np.uint8).reshape(-1,4)[:,:3].tobytes())
    log["mix"] = dict(**m,samples=n,primary_fire=len(gun),mapping_max_ms=err,
                      reviewed_fire=sum(e.get("basis")=="reviewed" and e["kind"]=="fire" for _,e in events),
                      peak_dbfs=round(float(20*np.log10(np.max(np.abs(track)))),3))
    return log


def bridge(join):
    t=join["frame"]
    kind=join["method"]
    if kind in ("match","fpv"):
        # Measure destination geometry in 1080p before upscaling. Static transforms
        # per affected frame avoid dependence on FFmpeg's filter-local frame clock.
        n=join["frames"]
        for j in range(n-1):
            w=(1+np.cos(np.pi*j/(n-1)))/2
            z=1+w*(join["scale"]-1)
            x=960*(1-z)+w*join["dx"]
            y=540*(1-z)+w*join["dy"]
            corners=":".join(f"{x+i*1920*z:.5f}:{y+k*1080*z:.5f}" for k in (0,1) for i in (0,1))
            yield f"perspective={corners}:sense=destination:interpolation=cubic:enable='eq(n,{t+j})'"
    if kind in ("ground","cover"):
        # Use only over an actual surface/occluder in the plates.
        for i in range(1,11):
            alpha=np.sin(i*np.pi/20)**2
            if kind=="ground":
                yield (f"drawbox=x=0:y=0:w=iw:h=ih:color=black@{alpha:.6f}:t=fill:"
                       f"enable='eq(n,{t-11+i})+eq(n,{t+10-i})'")
            else:
                # Continue travelling right-to-left on the far side of the cut.
                w=round(1920*alpha)
                for x,f in ((1920-w,t-11+i),(0,t+10-i)):
                    yield f"drawbox=x={x}:y=0:w={w}:h=ih:color=black@{alpha:.6f}:t=fill:enable='eq(n,{f})'"


def composite(media,work,r,paths,size):
    listing = work/"plates.ffconcat"
    # Only paths generated by Bank within this project are used by the concat demuxer.
    import re
    require(len(paths)==len(r["clips"]) and all(p.parent==work.parent/"plates"
            and re.fullmatch(cache.STEM+r"\.mp4",p.name) for p in paths),"无损片段引用异常。")
    listing.write_text("ffconcat version 1.0\n"+"".join(
        f"file '../plates/{p.name}'\nduration {c['n']/FPS:.10f}\n"
        for p,c in zip(paths,r["clips"])),encoding="ascii")
    inputs = ["-f","concat","-safe","0","-i",listing.name,"-i","mix.wav"]
    chain = ["settb=1/120","setpts=N","setsar=1","unsharp=5:5:0.30:3:3:0"]
    for join in r["cuts"]:
        chain.extend(bridge(join))
        if join["method"]=="whip":
            t = join["frame"]
            for w,d in ((6,4),(4,7),(2,12)):
                chain.append(f"avgblur=sizeX={d}:sizeY=1:enable='between(n,{t-w},{t+w-1})'")
    # End release is global. Never fade across an interior round or obscure a last kill.
    fade = min(r.get("end_frames",30),r["clips"][-1]["n"]//4,r["frames"]-max(r["kills"].values(),default=-30)-18)
    if fade>=3:
        chain.append(f"fade=t=out:s={r['frames']-fade}:n={fade-1}")
    fx = ["[0:v]"+",".join(chain)+"[v0]"]
    if r["overlays"]:
        renderer.compile_tools(work,["Titles","Card"])
        for i,entry in enumerate(r["overlays"]):
            args = SimpleNamespace(card_layer=None,logo=None,**entry["style"])
            src = renderer.layer(media,work,entry,args)
            src.rename(work/f"layer{i}.mov")
        layers = [work/f"layer{i}.mov" for i in range(len(r["overlays"]))]
        renderer.overlays(media,work,r["overlays"],SimpleNamespace(card_layer=None,phases=None),
                          inputs,fx,layers=layers)
    tag = f"[v{len(r['overlays'])}]"
    if size[0]==3840:
        fx.append(tag+"scale=3840:2160:flags=lanczos+accurate_rnd,format=yuv420p10le[up]")
        tag = "[up]"
        encoder = ["-c:v","libx265","-preset","fast","-crf","15","-tag:v","hvc1","-pix_fmt","yuv420p10le"]
    else:
        encoder = ["-c:v","libx264","-threads","16","-preset","fast","-crf","13","-pix_fmt","yuv420p"]
    fx.append(tag+renderer.BT709+"[delivery]")
    tag="[delivery]"
    (work/"filters.txt").write_text(";".join(fx),encoding="ascii")
    return [*inputs,"-filter_complex_threads","7","-filter_complex_script","filters.txt",
            "-map",tag,*encoder,"-g","240","-r","120"]


def approved(state,previous,cut):
    if (state.get("workflow",{}).get("mode")=="A" and state["workflow"]["delivery"]=="4K120"
            and not state["review"] and not state["changes"]):
        return
    sha = (state["review"] or {}).get("sha256")
    require(not state["changes"] and sha and state["approved_cut"]==sha and
            any(q["cut"]==cut and q["movie"]==sha and q["size"]==[1920,1080] for _,q in previous),
            "4K 需要本次剪辑对应的整片确认，不能沿用旧版或未复核的决定。")


def completed(folder):
    import re
    for d in folder.iterdir():
        if not re.fullmatch(r"[0-9a-f]{64}-(1080|2160)",d.name):
            continue
        p = checked(checked(d)/"highlight.mp4")
        q = read(checked(d/"qc.json"))
        require(q["decode"]=="pass" and p.stat().st_nlink==1 and q["movie"]==file_digest(p)
                and d.name==q["cut"]+"-"+str(q["size"][1]) and
                q["seal"]==digest({k:v for k,v in q.items() if k!="seal"}),
                "历史输出发生变化，已保留现场。")
        if "timeline" in q:
            r = read(checked(d/"timeline.json"))
            require(q["timeline"]==digest(r) and q["sync"]==digest(read(checked(d/"sync.json")))
                    and r.get("recipe",{})==read(checked(d/"recipe.json")), "时间线或声音记录有变。")
        yield p,q


def render(project_dir,media,state,r,uhd,unchanged):
    home = cache.directory(project_dir,"movie")
    outputs = cache.directory(home,"versions")
    size = (3840,2160) if uhd else (1920,1080)
    plate_ids,visual,cut = keys(r,engine(media),size)
    dest = outputs/f"{cut}-{size[1]}"
    with cache.writer(home):
        previous = list(completed(outputs))
        if uhd:
            approved(state,previous,cut)
        matching = next((p for p,q in previous if q["visual"]==visual),None)
        status = dict(cut=cut,phase="begin",rendered=[],reused=[],copy_video=bool(matching),
                      revision=state["revision"],recipe=r.get("recipe",{}),height=size[1])
        if dest.exists():
            require(any(p.parent==dest for p,_ in previous),"同名版本异常。")
            unchanged()
            status.update(phase="complete",path=str(dest/"highlight.mp4"),verified_existing=True,
                          reused=[c["shot"] for c in r["clips"]])
            cache.save(home/"progress.json",status)
            return dict(path=str(dest/"highlight.mp4"),cut=cut,reused="complete",rendered=[])
        bank = cache.Bank(home)
        clips = r["clips"]
        pending = [None if matching else bank.find(k,c) for k,c in zip(plate_ids,clips)]
        estimate = r["frames"]*3600000
        need = 0 if matching else sum(c["n"]*3600000 for item,c in zip(pending,clips) if not item)
        reserve = r["frames"]*(600000 if uhd else 200000)
        bank.trim(estimate,need+reserve)
        def check(phase):
            status["phase"] = phase
            cache.save(home/"progress.json",status)
        with tempfile.TemporaryDirectory(dir=home,prefix="work-") as td:
            work = Path(td)
            paths = []
            if not matching:
                if not all(pending):
                    check("compile")
                    renderer.compile_tools(work,["Sample"])
                for i,(key,c,hit) in enumerate(zip(plate_ids,clips,pending)):
                    check(c["shot"])
                    if not hit:
                        start = time.perf_counter()
                        receipt = renderer.plate(media,work,(i,c))
                        hit = bank.add(key,work/f"{i:03}.mp4",receipt,time.perf_counter()-start)
                        status["rendered"].append(c["shot"])
                    else:
                        status["reused"].append(c["shot"])
                    paths.append(hit[0])
                    check("sampled")
            check("audio")
            log = mix(media,work,r,(state["music"] or {}).get("path"))
            check("mux")
            args = (["-i",matching,"-i","mix.wav","-map","0:v:0","-c:v","copy"] if matching
                    else composite(media,work,r,paths,size))
            result = cache.directory(work,"result")
            out = result/"highlight.mp4"
            sp.run([media/"ffmpeg.exe","-v","error","-xerror",*args,"-map","1:a:0","-c:a","aac",
                    "-b:a","320k",*renderer.DELIVERY,"-movflags","+faststart",out],cwd=work,check=True,timeout=21600)
            check("verify")
            qc = renderer.verify(media,out,r,size=size)
            qc.update(cut=cut,visual=visual,plates=plate_ids,movie=file_digest(out),audio=log["mix"],
                      project=state["id"],revision=state["revision"],quality_profile=r["quality_profile"],
                      rhythm=dict(finished_frames=r["frames"],
                                  rendered_motion_frames=sum(len(c["rhythm"]["vectors"]) for c in clips)),
                      timeline=digest(r),sync=digest(log))
            qc["seal"] = digest(qc)
            for name,data in (("timeline",r),("sync",log),("qc",qc)):
                cache.save(result/(name+".json"),data)
            cache.save(result/"recipe.json",r.get("recipe",{}))
            unchanged()
            require(not checked(dest).exists(), "已有相同版本，禁止覆盖。")
            result.rename(dest)
            status.update(path=str(dest/"highlight.mp4"),frames=r["frames"],mix=log["mix"],
                          cache_bytes=bank.trim(estimate,done=True),evicted_bytes=bank.evicted)
            check("complete")
            return status
