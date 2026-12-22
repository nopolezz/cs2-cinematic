"""Offline musical cues and whole-highlight selection. No project mutation."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import sys
import numpy as np

if __name__ == "__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from cutlist import require


def analyse(pcm):
    """10 ms positive spectral flux and relative energy, not lyric recognition."""
    require(pcm.ndim==1 and len(pcm)>=24000 and np.isfinite(pcm).all() and np.max(np.abs(pcm))>.0001,
            "音乐过短、静音或有异常采样。")
    frames=np.lib.stride_tricks.sliding_window_view(pcm,480)[::120]
    prev,flux=None,[]
    for i in range(0,len(frames),1000):
        spec=np.log1p(np.abs(np.fft.rfft(frames[i:i+1000]*np.hanning(480)))*8)
        diff=np.diff(spec,axis=0,prepend=spec[:1] if prev is None else prev)
        flux.extend(np.maximum(diff,0).mean(1))
        prev=spec[-1:]
    x=np.array(flux)
    x=np.maximum(x-np.convolve(x,np.ones(25)/25,"same"),0)
    lag=max(range(30,101),key=lambda n:np.sum(x[n:]*x[:-n]))
    fit=float(np.sum(x[lag:]*x[:-lag])/max(np.sum(x*x),1e-9))
    high=max(float(np.percentile(x,96)),1e-5)
    peaks=[]
    for i in np.flatnonzero(x>=max(.001,high*.4)):
        if x[i]==max(x[max(0,i-8):i+9]) and (not peaks or i*10+20-peaks[-1][0]>=90):
            peaks.append([int(i*10+20),round(float(min(2,x[i]/high)),3)])
    blocks=[float(np.sqrt(np.mean(pcm[i:i+24000]**2))) for i in range(0,len(pcm),24000)]
    scale=max(np.percentile(blocks,90),1e-6)
    sections=[]
    for i,value in enumerate(blocks):
        level="low" if value<.48*scale else "high" if value>.82*scale else "mid"
        if not sections or sections[-1]["energy"]!=level:
            sections.append(dict(start_ms=i*2000,energy=level))
    return dict(duration_ms=len(pcm)//12,pulse_bpm=round(6000/lag,2) if fit>.18 and len(peaks)>=5 else None,
                periodicity=round(fit,3),sections=sections,peaks=peaks)


def scan(media,path):
    data=subprocess.check_output([media/"ffmpeg.exe","-nostdin","-v","error","-xerror","-i",path,
            "-map","0:a:0","-t","1800","-ac","1","-ar","12000","-f","f32le","-"],timeout=240)
    require(len(data)<1800*12000*4,"请先选定不足 30 分钟的段落。")
    return analyse(np.frombuffer(data,"<f4"))


def select(rows,budget):
    """Pareto frontier of full scenes. Never cut inside an engagement."""
    require(isinstance(rows,list) and 0<len(rows)<=100 and type(budget) is int and 0<budget<=216000,
            "请给出片长与完整候选段。")
    seen,options=[],{0:(0,())}
    for row in rows:
        key,n,w=row["id"],row["frames"],row["priority"]
        require(isinstance(key,str) and key.strip() and key not in seen and type(n) is int and n>0
                and type(w) is int and 0<w<=100 and type(row.get("keep",False)) is bool,"候选段有误。")
        seen.append(key)
        new={} if row.get("keep") else options.copy()
        for size,(value,ids) in options.items():
            if size+n<=budget and new.get(size+n,(-1,))[0]<value+w:
                new[size+n]=(value+w,ids+(key,))
        best=-1
        options={}
        for size in sorted(new):
            if new[size][0]>best:
                options[size]=new[size]
                best=new[size][0]
    require(options and max(options)>0,"保留完整高光需要更长的音乐，请延长或重组乐句。")
    frames=max(options)
    chosen=options[frames][1]
    return dict(frames=frames,selected=list(chosen),consider_omitting=[k for k in seen if k not in chosen],
                advice_only=True)


def suggest(song,report,recipe):
    """Find a common phase, then trial small changes with the composition guards."""
    from movie_timeline import move_hits
    from copy import deepcopy
    require(not set(recipe)&{"phrases","anchors"},"已有分段或多点对齐，请直接预检。")
    times=np.asarray(song["peaks"])
    require(len(times)>0 and report["kills"],"没有足够清晰的起音或命中。")
    span=song["duration_ms"]-report["frames"]*1000/120
    require(span>=0,"原曲不足，请重组乐句或减少整段高光。")
    base=report["mix"]["offset"]/48
    targets=np.array(list(report["kills"].values()))*1000/120
    offsets={base}
    if not set(recipe)&{"sync","music_ms"}:
        for target in targets[:8]:
            offsets.update(float(t-target) for t in times[:,0] if target<=t<=target+span)
    def score(offset):
        t=targets+offset
        p=np.searchsorted(times[:,0],t)
        return np.maximum.reduce([times[j,1]*np.exp(-((times[j,0]-t)/45)**2)
                                  for j in (np.maximum(p-1,0),np.minimum(p,len(times)-1))]).sum()
    base=max(sorted(offsets),key=score)
    require(0<=base<=span,"指定起点后音乐不足。")
    edits,skipped=[],[]
    for clip in report["clips"]:
        keys=[f"{clip['section']}/{t}" for t in clip["hits"]]
        if recipe.get("sync",{}).get("event") in keys:
            continue
        pairs=[(abs(t-base-report["kills"][k]*1000/120),k,t) for k in keys
               for t in times[:,0] if abs(t-base-report["kills"][k]*1000/120)<=55]
        if not pairs:
            continue
        err,k,t=min(pairs)
        if err<4.17:
            continue
        proposal=dict(event=k,ms=round(float(t-base),4))
        try:
            move_hits([deepcopy(clip)],report["overlays"],[proposal],report["kills"].copy())
        except ValueError:
            skipped.append(k)
        else:
            edits.append(proposal)
    result=dict(recipe,anchors=edits)
    if "sync" not in recipe:
        result.update(music_ms=round(base,5))
    return dict(recipe=result,protected=skipped,pulse_bpm=song["pulse_bpm"],
                duration_ms=song["duration_ms"],sections=song["sections"],advice_only=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("song",type=Path)
    p.add_argument("--media",type=Path)
    p.add_argument("--sections",type=Path)
    p.add_argument("--budget-ms",type=int)
    p.add_argument("--detail",action="store_true")
    a=p.parse_args()
    import archive, probes, setup_env as setup
    media=a.media or probes.media(setup.settings(setup.owned(setup.ROOT)),setup.ROOT)[0]
    require(media,"找不到项目 FFmpeg。")
    song=scan(media,archive.plain(a.song))
    if a.sections:
        n=song["duration_ms"] if a.budget_ms is None else a.budget_ms
        require(n<=song["duration_ms"],"选段预算长于音乐。")
        song["selection"]=select(json.loads(archive.plain(a.sections).read_text("utf-8-sig")),n*120//1000)
    song["peak_count"]=len(song["peaks"])
    if not a.detail:
        song.pop("peaks")
    print(json.dumps(song,ensure_ascii=False,allow_nan=False))


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError) as exc:
        sys.exit("音乐分析停止。"+str(exc))
