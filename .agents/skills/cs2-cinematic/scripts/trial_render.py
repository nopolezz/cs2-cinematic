"""Silent window rendering. Share unchanged lossless plates between the two versions."""
from pathlib import Path
from fractions import Fraction
from types import SimpleNamespace
import shutil
import subprocess as sp

import render_edit as renderer
import media_check
import source_metrics
import storyboard as sb
from cutlist import FPS,require


def graphics(tl,logo,card_layer):
    asset=card_layer or logo
    require(not (logo and card_layer) and (tl["card_style"]=="custom")==bool(card_layer),
            "请沿用原卡面类型。")
    require((media_check.file_digest(asset) if asset else None)==tl.get("card_asset_sha256"),
            "队标或卡面文件与原版不匹配。")
    return SimpleNamespace(logo=logo,card_layer=card_layer,card_color=tl["card_color"],
                           card_style=tl["card_style"],beats=tl.get("clutch_beats"),phases=tl.get("card_phases"))


def check_receipt(c,z):
    require(z["sampled"]==z["frames"]==c["n"] and 0<z["read"]<=c["count"]
            and z["shutter"]==c["post"].get("shutter",270),
            "快门或实际精修帧数不符。")
    require(z["motion"]==c["rhythm"]["vectors"] and
            {x["n"] for x in z["probes"] if "changed" in x}=={v[0] for v in z["motion"]},
            "实际方向模糊帧位与计划不符。")
    seen={x["n"] for x in z["probes"]}
    require(len(seen)==len(z["probes"]) and seen=={0,c["n"]//2,c["n"]-1}|{v[0] for v in z["motion"]},
            "精修抽查帧缺失或重复。")


def encode(media,work,tl,area,assets,numbers,out):
    clips=[tl["clips"][i] for i in area["indices"]]
    listing=work/"plates.ffconcat"
    listing.write_text("ffconcat version 1.0\n"+"".join(
        "file '%03d.mp4'\nduration %.10f\n"%(num,c["n"]/FPS) for num,c in zip(numbers,clips,strict=True)),encoding="ascii")
    lo=area["start"]
    start=lo-clips[0]["a"]
    n=area["frames"]
    fade=min(30,tl["clips"][-1]["n"]//4)
    filters=f"trim=start_frame={start}:end_frame={start+n},settb=1/120,setpts=N,setsar=1,unsharp=5:5:0.30:3:3:0"
    if area["end"]>tl["frames"]-fade:
        filters+=f',fade=t=out:s={tl["frames"]-fade-lo}:n={max(1,fade-1)}'
    inputs=["-f","concat","-safe","1","-i",listing.name]
    fx=["[0:v]"+filters+"[v0]"]
    renderer.overlays(media,work,area["layers"],assets,inputs,fx,first=1,offset=lo)
    sp.run([media/"ffmpeg.exe","-nostdin","-v","error","-xerror","-n",*inputs,
            "-filter_complex_threads","7","-filter_complex",";".join(fx),
            "-map",f"[v{len(area['layers'])}]","-an","-c:v","libx264","-threads","12","-preset","fast",
            "-crf","13","-g","240","-pix_fmt","yuv420p","-r","120","-movflags","+faststart",out],
           cwd=work,check=True,timeout=1800)
    stream,=renderer.info(media,out)
    require((stream["width"],stream["height"],int(stream["nb_frames"]))==(1920,1080,n) and
            Fraction(stream["avg_frame_rate"])==Fraction(stream["r_frame_rate"])==FPS
            and not source_metrics.packet_clock(media,out,stream),"局部渲染输出时钟、尺寸或帧数不符。")
    return dict(file=out.name,sha256=media_check.file_digest(out),frames=n,fps=FPS,size=[1920,1080])


def run(media,work,cache,tl,area,assets,out):
    require(shutil.disk_usage(work).free>sum(tl["clips"][i]["n"] for i in area["indices"])*3600000+1024**3,
            "临时无损片段空间不足。")
    numbers=[]
    readings=[]
    for index in area["indices"]:
        clip=tl["clips"][index]
        key=sb.digest(clip)
        if key not in cache:
            number=len(cache)
            receipt=renderer.plate(media,work,(number,clip),probe=True)
            cache[key]=(number,receipt)
        number,receipt=cache[key]
        check_receipt(clip,receipt)
        numbers.append(number)
        readings.append(dict(index=index+1,clip=key,**receipt))
    output=encode(media,work,tl,area,assets,numbers,out)
    output["receipts"]=readings
    return output
