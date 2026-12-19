"""Isolated OpenCV process. Input only from a freshly collected edit timeline."""
from pathlib import Path
import json
import subprocess as sp
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import cv2 as cv
import numpy as np
from cutlist import require
from structure_texture import Scanner


def ranges(parts):
    spans = []
    for a,b in sorted((s["first"],s["first"]+s["count"]) for s in parts):
        if spans and a<=spans[-1][1]:
            spans[-1][1] = max(spans[-1][1],b)
        else:
            spans.append([a,b])
    return spans


def frames(ffmpeg,path,spans):
    # Absolute decoder frame numbers; trim unused tails, never time-seek.
    select = "+".join(f"between(n,{a},{b-1})" for a,b in spans)
    vf = f"trim=end_frame={spans[-1][1]},select='{select}',scale=480:270:flags=area"
    cmd = [ffmpeg,"-nostdin","-v","error","-xerror","-threads","4","-i",path,
           "-map","0:v:0","-an","-filter_threads","2","-vf",vf,"-fps_mode","passthrough",
           "-pix_fmt","bgr24","-f","rawvideo","-"]
    size = 480*270*3
    with tempfile.TemporaryFile() as err, sp.Popen(cmd,stdout=sp.PIPE,stderr=err) as proc:
        try:
            for a,b in spans:
                for n in range(a,b):
                    data = proc.stdout.read(size)
                    require(len(data)==size,"原片提前结束或解码残缺。")
                    yield n,np.frombuffer(data,np.uint8).reshape(270,480,3)
            require(not proc.stdout.read(1),"原片解码帧数超过指定区间。")
            if proc.wait(timeout=30):
                err.seek(0)
                raise ValueError("原片解码失败。"+err.read(240).decode("utf8","replace"))
        finally:
            if proc.poll() is None:
                proc.kill()


def scan_parts(parts, stream, factory=None):
    pending = sorted(parts,key=lambda s:s["first"],reverse=True)
    active = {}
    result = []
    for n,image in stream:
        while pending and pending[-1]["first"]==n:
            s = pending.pop()
            active[s["index"]] = (s,factory(s) if factory else Scanner(n,s["count"],s["fps"]))
        require(active,"解码帧与入剪区间不一致。")
        for i,(s,scanner) in list(active.items()):
            scanner.add(n,image)
            if n+1==s["first"]+s["count"]:
                result.append(dict({k:v for k,v in s.items() if k!="boxes"},**scanner.finish()))
                del active[i]
    require(not pending and not active and len(result)==len(parts),"有未完成的入剪片段。")
    return result


def run(request):
    cv.setNumThreads(2)
    cv.setRNGSeed(0)
    result = []
    factory = None
    if request.get("motion"):
        from flow_scan import Motion
        factory = Motion
    decoded = 0
    for source in request["sources"]:
        parts = source["parts"]
        spans = ranges(parts)
        path = Path(source["path"])
        require(path.is_absolute() and path.name=="video.mp4" and path.is_file(),"缺少本地原片。")
        result.extend(scan_parts(parts,frames(request["ffmpeg"],path,spans),factory))
        decoded += sum(b-a for a,b in spans)
    return dict(decoded=decoded,opencv=cv.__version__,clips=sorted(result,key=lambda c:c["index"]))


if __name__=="__main__":
    json.dump(run(json.load(sys.stdin)),sys.stdout,ensure_ascii=False,allow_nan=False,separators=(",",":"))
