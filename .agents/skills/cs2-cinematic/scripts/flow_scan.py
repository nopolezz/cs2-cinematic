"""D3-B. Multiscale checks within one unretimed contiguous source clip."""
from collections import Counter
import cv2 as cv
import numpy as np

from cutlist import require
from flow_fit import GRID, Frame, estimate, inside, warp
from structure_texture import Scanner
from flow_local import Local


def compare(chain,direct):
    if direct is None or not chain or any(m is None for m in chain):
        return None
    pts=GRID
    valid=np.ones(len(pts),bool)
    for mat in chain:
        pts=warp(mat,pts)
        valid &= inside(pts)
    end=warp(direct,GRID)
    valid &= inside(end)
    if valid.sum()<6:
        return None
    return round(float(np.median(np.linalg.norm(pts[valid]-end[valid],axis=1))),3)


def classify(rows):
    # No evidence is not a break. Require spatial disruption plus loss at
    # several baselines, and usable background on at least one side.
    for i,row in enumerate(rows):
        if i==0:
            row["state"]="start"
            continue
        short=row["pairs"][0]
        raw=row["raw"]
        if "model" not in short:
            neighbours=rows[max(1,i-3):i]+rows[i+1:i+4]
            supported=any("model" in z["pairs"][0] and abs(z["raw"]-raw)<=row["radius"] for z in neighbours)
            lost=sum(p.get("reason") in ("lost","distribution") for p in row["pairs"])
            rupture=(supported and row["jump"] and short["gap"]==1 and lost>=2
                     and short["points"]>=30 and not any("model" in p for p in row["pairs"]))
            row["state"]="break" if rupture else "unknown"
        else:
            complex_motion=any("model" not in p or p.get("drift_px",0)>3.5 for p in row["pairs"][1:])
            row["state"]="complex" if complex_motion or row["jump"] else "continuous"


class Motion:
    def __init__(self,part):
        self.part=part
        self.first,self.fps=part["first"],part["fps"]
        self.stride=self.fps//120
        self.length=part["count"]
        self.base=Scanner(self.first,self.length,self.fps)
        self.cache={}
        self.pairs={}
        self.tracks={}
        self.local=Local()
        self.rows=[]
        self.detail_to=-1
        self.previous=None
        self.totals=Counter()

    def pair(self,a,b):
        if (a,b) not in self.pairs:
            tracks=[] if b-a<=self.stride else None
            mat,stats=estimate(self.cache[a],self.cache[b],tracks)
            if tracks:
                self.tracks[a,b]=tracks
            self.pairs[a,b]=mat,dict(stats,gap=b-a)
            self.totals[b-a]+=1
        return self.pairs[a,b]

    def inspect(self,n,full):
        s=self.stride
        row=dict(raw=n+self.first,pairs=[],jump=False,radius=s*4)
        self.rows.append(row)
        if not n:
            return
        delta=self.base.tiles[n][4]
        jump=self.base.rows[n]["change"]>16 and np.count_nonzero(delta>18)>=18
        row["jump"]=bool(jump)
        gaps=([1] if full else [])+[s]
        if full or n%(2*s)==0 or n==self.length-1:
            gaps.extend([2*s,4*s,8*s])
        for gap in gaps:
            if gap>n:
                continue
            mat,info=self.pair(n-gap,n)
            entry=info.copy()
            if gap>s or (gap==s and full):
                hop=1 if gap==s else s
                chain=[self.pair(k,k+hop)[0] for k in range(n-gap,n,hop)]
                drift=compare(chain,mat)
                if drift is not None:
                    entry["drift_px"]=drift
            row["pairs"].append(entry)
        if not row["pairs"]:
            row["pairs"].append(self.pair(0,n)[1].copy())
        # Speed and acceleration at a fixed 120 Hz cadence, never across a cut.
        if n%s==0:
            p=next((p for p in row["pairs"] if p["gap"]==s),None)
            velocity=None
            if p and "model" in p:
                velocity=np.array([p["dx"],p["dy"]])*120
                row["speed_px_s"]=round(float(np.linalg.norm(velocity)),2)
                if self.previous is not None:
                    row["accel_px_s2"]=round(float(np.linalg.norm(velocity-self.previous)*120),2)
            self.previous=velocity

    def add(self,raw,img):
        self.base.add(raw,img)
        n=raw-self.first
        self.local.push(n,img)
        s=self.stride
        boxes=self.part.get("boxes")
        self.cache[n]=Frame(cv.cvtColor(img,cv.COLOR_BGR2GRAY),self.part["kind"]=="pov",
                            boxes[n] if boxes else ())
        if n and (self.base.rows[n]["change"]>12 or np.count_nonzero(self.base.tiles[n][4]>30)>=3):
            self.detail_to=n+s
        if n%s and n!=self.length-1:
            return
        prev=self.rows[-1]["raw"]-self.first if self.rows else -1
        full=n>0 and (self.detail_to>prev or n-prev<s or self.pair(prev,n)[0] is None)
        for k in range(prev+1 if full else n,n+1):
            self.inspect(k,full)
        self.local.block(prev,n,full,self)
        self.tracks={k:v for k,v in self.tracks.items() if k[0]>=n}
        for k in list(self.cache):
            if k<=n-8*s:
                del self.cache[k]
        self.pairs={k:v for k,v in self.pairs.items() if k[0]>n-8*s}

    def finish(self):
        report=self.base.finish()
        classify(self.rows)
        states=Counter(row["state"] for row in self.rows)
        require(self.rows[-1]["raw"]==self.first+self.length-1,"运动序列未覆盖尾帧。")
        return dict(local=self.local.finish(),motion=dict(states=dict(states),pairs=dict(self.totals),rows=self.rows,
                    masked=sum(bool(x) for x in self.part.get("boxes",[]))),**report)
