"""D3-C1..C3. Compensate the background and localize unexplained changes."""
from collections import Counter, deque

import cv2 as cv
import numpy as np

from flow_fit import W,H,warp,inside

FINE=(32,18)
LEVELS=((8,5),(16,9),FINE)
KERNEL=np.ones((3,3),np.uint8)


def grid(a,shape=FINE):
    return cv.resize(a.astype(np.float32,copy=False),shape,interpolation=cv.INTER_AREA)


def compensated(old,mat):
    # Warp image and coverage in the same direction. Exclude interpolated
    # border pixels plus a support margin for the spatial filters.
    if mat is None or mat.shape!=(3,3) or not np.isfinite(mat).all():
        return None,None
    mask=cv.warpPerspective(np.full((H,W),255,np.uint8),mat,(W,H))
    valid=cv.erode((mask==255).astype(np.uint8),KERNEL,iterations=3)
    if cv.countNonZero(valid)<H*W*.35:
        return None,None
    return cv.warpPerspective(old,mat,(W,H)),valid


def appearance(image):
    y,cr,cb=cv.split(cv.cvtColor(image,cv.COLOR_BGR2YCrCb))
    soft=cv.GaussianBlur(y,(5,5),1)
    edge=cv.morphologyEx(soft,cv.MORPH_GRADIENT,KERNEL)
    texture=cv.absdiff(y,soft)
    return y,cr,cb,edge,texture


def differences(pred,current,valid):
    a,b=appearance(pred),appearance(current)
    # Subtract common brightness offsets without normalizing a local change away.
    sample=valid[::6,::6].astype(bool)
    shift=float(np.median((b[0][::6,::6].astype(np.int16)-a[0][::6,::6])[sample]))
    y=cv.absdiff(cv.add(a[0],shift),b[0])
    colour=cv.max(cv.absdiff(a[1],b[1]),cv.absdiff(a[2],b[2]))
    edge=cv.absdiff(a[3],b[3])
    detail=cv.absdiff(a[4],b[4])
    return cv.merge([cv.multiply(z,valid) for z in (y,colour,edge,detail)]),shift


def loss_grid(tracks,mat,valid):
    def count(points):
        if not len(points):
            return np.zeros((18,32),np.int32)
        xy=warp(mat,points)
        x,y=xy[inside(xy)].astype(int).T
        ok=valid[y,x]>0
        return np.bincount((y[ok]//15)*32+x[ok]//15,minlength=576).reshape(18,32)
    total,kept=map(count,tracks)
    return total,total-kept


def evidence(delta,valid,shape):
    coverage=grid(valid,shape)
    values=grid(delta,shape)/np.maximum(coverage[:,:,None],.01)
    y,c,e,t=values.transpose(2,0,1)
    # Both appearance and structure must change, or one needs independent
    # support from the loss of previously distributed background features.
    appearance_score=np.maximum(y/26,c/13)
    structure_score=np.maximum(e/12,t/5)
    score=np.minimum(appearance_score,structure_score)
    score[coverage<.7]=0
    return values,coverage,score


def components(active,values,total,lost,valid,boxes):
    padded=np.pad(active.astype(np.uint8),2)
    joined=cv.morphologyEx(padded,cv.MORPH_CLOSE,KERNEL)[2:-2,2:-2]
    joined[valid<.7]=0
    n,labels,stats,_=cv.connectedComponentsWithStats(joined,connectivity=8)
    result=[]
    for k in range(1,n):
        x,y,w,h,size=map(int,stats[k])
        chosen=labels==k
        hit=chosen&active
        if hit.sum()<4 or size<5:
            continue
        left,top,right,bottom=x*15,y*15,(x+w)*15,(y+h)*15
        count=int(total[chosen].sum())
        gone=int(lost[chosen].sum())
        loss=round(gone/count,3) if count else None
        means=values[hit].mean(axis=0)
        overlap=any(max(left,l/4)<min(right,r/4) and max(top,t/4)<min(bottom,b/4)
                    for l,t,r,b in boxes)
        result.append(dict(box=[left,top,right,bottom],cells=np.flatnonzero(chosen).tolist(),
                    area=round(size/576,4),border=0 in (x,y) or right==W or bottom==H,
                    projected_overlap=overlap,points=count,lost=gone,loss=loss,
                    residual=[round(float(z),2) for z in means]))
    return sorted(result,key=lambda r:-r["area"])


def exposure(old,current):
    # Fallback only when LK failed. A uniform offset must predict almost
    # every pixel, including the edges. Never excuse a blank or clipped frame.
    a,b=(cv.cvtColor(im,cv.COLOR_BGR2GRAY) for im in (old,current))
    if min(a.std(),b.std())<14:
        return False
    shift=float(np.median(b.astype(np.int16)-a))
    if not 10<=abs(shift)<=100:
        return False
    diff=cv.absdiff(cv.add(old,(shift,)*3),current)
    return bool(np.mean(diff>6)<.008 and grid(diff).max()<10)


def context(regions,pred,current,boxes):
    # Fractions are over the connected cells, not their rectangular hull.
    before,after=(cv.cvtColor(im,cv.COLOR_BGR2GRAY) for im in (pred,current))
    old,new=grid(before).ravel(),grid(after).ravel()
    dark=grid(after<8).ravel()
    warm=[]
    for im in (pred,current):
        b,g,r=cv.split(im)
        warm.append(grid((r>=210)&(g>=115)&(cv.subtract(r,b)>42)).ravel())
    yy,xx=np.mgrid[7:270:15,7:480:15]
    projected=np.zeros_like(xx,bool)
    for l,t,r,b in boxes:
        projected|=(xx>=l/4)&(xx<r/4)&(yy>=t/4)&(yy<b/4)
    for z in regions:
        ids=z["cells"]
        delta=new[ids]-old[ids]
        z.update(light_delta=round(float(delta.mean()),2),
                 warm_delta=round(float((warm[1][ids]-warm[0][ids]).mean()),4),
                 dark=round(float(dark[ids].mean()),4),
                 actor=round(float(projected.ravel()[ids].mean()),3) if boxes else None)


class Local:
    """Short-lived images only. No sharing of thresholds across cuts."""
    def __init__(self):
        self.images={}
        self.history=deque(maxlen=16)
        self.rows=[]
        self.counts=Counter()
        self.detail=False

    def push(self,n,img):
        if n:
            diff=cv.absdiff(img,self.images[n-1])
            self.detail |= bool(grid(diff).max()>30)
        self.images[n]=img

    def check(self,a,b,scanner):
        mat,_=scanner.pair(a,b)
        pred,valid=compensated(self.images[a],mat)
        entry=dict(raw=scanner.first+b,gap=b-a)
        self.rows.append(entry)
        if pred is None:
            entry["exposure"]=exposure(self.images[a],self.images[b])
            entry["state"]="unknown"
            self.counts["unknown"]+=1
            return
        delta,shift=differences(pred,self.images[b],valid)
        scales=[evidence(delta,valid,shape) for shape in LEVELS]
        values,coverage,score=scales[-1]
        total,lost=loss_grid(scanner.tracks[a,b],mat,valid)
        # Pool sparse support over a neighbourhood. Do not treat missing
        # points in originally textureless regions as failed tracks.
        pools=[cv.boxFilter(z.astype(np.float32),-1,(3,3),normalize=False,
                            borderType=cv.BORDER_CONSTANT) for z in (total,lost)]
        dropout=(pools[0]>=4)&(pools[1]>=.7*pools[0])
        y,c,e,t=values.transpose(2,0,1)
        strong=dropout&((y>25)|(c>14)|(e>16)|(t>6))
        threshold=1.
        if len(self.history)>=6:
            hist=np.asarray(self.history)
            median=np.median(hist,axis=0)
            threshold=np.clip(median+5*np.median(np.abs(hist-median),axis=0),1.,2.)
        self.history.append(score)
        support=np.maximum(*[cv.resize(s,FINE,interpolation=cv.INTER_NEAREST) for _,_,s in scales[:2]])
        active=((score>threshold)&((support>.58)|(score>1.5)) | strong)&(coverage>=.7)
        regions=components(active,values,total,lost,coverage,scanner.cache[b].boxes)
        status="candidate" if regions else "quiet"
        entry.update(state=status,valid=round(float(valid.mean()),4),brightness=shift)
        if regions:
            context(regions,pred,self.images[b],scanner.cache[b].boxes)
            entry.update(regions=regions,levels=[int(np.count_nonzero(s>1)) for _,_,s in scales],
                         heat=np.minimum(255,score*100).astype(np.uint8).ravel().tolist(),
                         invalid=np.flatnonzero(coverage<.7).tolist(),matrix=mat.round(8).tolist())
        self.counts[status]+=1

    def block(self,prev,n,full,scanner):
        if n:
            if full or self.detail:
                for b in range(prev+1,n+1):
                    self.check(b-1,b,scanner)
            else:
                self.check(prev,n,scanner)
        self.images={n:self.images[n]}
        self.detail=False

    def finish(self):
        return dict(counts=dict(self.counts),rows=self.rows)
