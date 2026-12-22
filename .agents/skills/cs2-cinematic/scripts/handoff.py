"""Calculate output-clock camera keys or measure a small POV handoff. Never launch CS2."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import sys

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from cutlist import require
import archive
import flight


def route(data):
    """Place authored xyz/aim nodes in output time, then invert the game clock."""
    start,end=data["trim"]
    ticks=flight.clock(data["flight"],start,end)
    nodes=data["nodes"]
    require(len(nodes)>=2 and nodes[0]["frame"]==0 and nodes[-1]["frame"]==len(ticks)-1,
            "路径首尾须覆盖完整曝光区间。")
    keys=[]
    errors=[]
    for point in nodes:
        frame=point["frame"]
        require(type(frame) is int and 0<=frame<len(ticks) and
                set(point)=={"frame","xyz","look_at","fov","roll"} and
                len(point["xyz"])==len(point["look_at"])==3 and
                all(type(x) in (float,int) and math.isfinite(x)
                    for x in [*point["xyz"],*point["look_at"],point["fov"],point["roll"]])
                and math.dist(point["xyz"],point["look_at"])>0 and 0<point["fov"]<180,
                "路径节点或朝向异常。")
        t=round(ticks[frame])
        require(not keys or t>keys[-1]["tick"],"轨迹节点过密，请拉开相邻节点。")
        keys.append(dict(tick=t,**{k:v for k,v in point.items() if k!="frame"}))
        errors.append(abs(t-ticks[frame]))
    return dict(keys=keys,max_rounding_ticks=round(max(errors),5),review=True)


def estimate(left,right):
    """Use only shared scenery. Estimate incoming -> outgoing in 1080p coordinates."""
    import cv2
    import numpy as np
    require(left.shape==right.shape==(1080,1920),"请提供两张相同时间的 1080p 机位画面。")
    mask=np.zeros_like(right)
    mask[90:700,140:1780]=255
    mask[90:300,1370:]=0
    mask[465:615,860:1060]=0
    pts=cv2.goodFeaturesToTrack(right,450,.012,16,mask=mask)
    require(pts is not None and len(pts)>=24,"共同远景纹理不足。")
    dest,ok,_=cv2.calcOpticalFlowPyrLK(right,left,pts,None)
    back,found,_=cv2.calcOpticalFlowPyrLK(left,right,dest,None)
    valid=(ok[:,0]>0)&(found[:,0]>0)&(np.linalg.norm(back[:,0]-pts[:,0],axis=1)<.8)
    src,dst=pts[valid,0],dest[valid,0]
    require(len(src)>=20,"同向稳定特征太少。")
    mat,kept=cv2.estimateAffinePartial2D(src,dst,ransacReprojThreshold=2.)
    require(mat is not None and kept.sum()>=20 and kept.mean()>=.65,"透视或遮挡差异过大。")
    src,dst=src[kept[:,0]>0],dst[kept[:,0]>0]
    require(np.ptp(src[:,0])>720 and np.ptp(src[:,1])>240,"匹配点过于集中。")
    z=round(float(mat[0,0]),5)
    if abs(z-1)<.0002:
        z=1.
    shift=np.median(dst-([960,540]+(src-[960,540])*z),axis=0)
    dx,dy=[round(float(n),2) if abs(n)>.05 else 0 for n in shift]
    error=np.linalg.norm(dst-([960,540]+(src-[960,540])*z+[dx,dy]),axis=1)
    require(1<=z<=1.045 and abs(dx)<=960*(z-1) and abs(dy)<=540*(z-1)
            and np.percentile(error,90)<2.5,"无法用无黑边的小幅平移缩放归位，请调整实际机位。")
    return dict(proposal=dict(method="fpv",frames=12,scale=z,dx=dx,dy=dy),
                matches=len(src),p90_px=round(float(np.percentile(error,90)),2),review=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    what=p.add_mutually_exclusive_group(required=True)
    what.add_argument("--route",type=Path)
    what.add_argument("--pair",type=Path,nargs=2)
    args=p.parse_args()
    if args.route:
        result=route(json.loads(archive.plain(args.route).read_text("utf-8-sig")))
    else:
        import cv2
        import numpy as np
        def read(path):
            buf=np.frombuffer(archive.plain(path).read_bytes(),np.uint8)
            img=cv2.imdecode(buf,cv2.IMREAD_GRAYSCALE)
            require(img is not None,"请使用清晰的对应帧。")
            return img
        result=estimate(*map(read,args.pair))
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))


if __name__=="__main__":
    try:
        main()
    except (ImportError,ValueError,KeyError,TypeError,OSError) as exc:
        sys.exit("归位检查停止。"+str(exc))
