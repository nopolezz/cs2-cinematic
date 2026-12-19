"""D3-A. Spatially distributed background LK with guarded model selection."""
import math
import cv2 as cv
import numpy as np

W,H = 480,270
CENTRE = np.float32([[240,135],[250,135],[240,145]])
GRID = np.float32([(30+x*60,27+y*54) for y in range(5) for x in range(8)])


def background(pov,boxes):
    mask=np.full((H,W),255,np.uint8)
    mask[:46,344:]=0
    mask[128:143,233:248]=0
    if pov:
        cv.fillPoly(mask,[np.int32([(136,270),(192,156),(288,156),(376,270)])],0)
    for x,y,u,v in boxes:
        cv.rectangle(mask,(int(x/4)-4,int(y/4)-4),(int(u/4)+4,int(v/4)+4),0,-1)
    return mask


def bins(p):
    return ((p[:,1]//54)*8+p[:,0]//60).astype(int)


def select(gray,mask):
    pts=cv.goodFeaturesToTrack(gray,1000,.008,5,mask=mask,blockSize=5)
    if pts is None:
        return np.empty((0,2),np.float32)
    pts=pts[:,0]
    # Cap each cell before fitting, preserving the strongest corners.
    cell=bins(pts)
    order=np.argsort(cell,kind="stable")
    start=np.cumsum(np.bincount(cell))-np.bincount(cell)
    return pts[order[np.arange(len(order))-start[cell[order]]<16]]


def warp(mat,p):
    return cv.perspectiveTransform(p.reshape(1,-1,2),mat)[0]


def inside(q):
    return (q[:,0]>=0)&(q[:,0]<W)&(q[:,1]>=0)&(q[:,1]<H)


def descriptor(mat):
    h,x,y=warp(mat,CENTRE)
    jac=np.column_stack((x-h,y-h))/10
    if not np.isfinite(jac).all() or not .25<float(np.linalg.det(jac))<4 or np.linalg.cond(jac)>2.5:
        return None
    dx,dy=h-CENTRE[0]
    return dict(dx=round(float(dx),3),dy=round(float(dy),3),
                scale=round(math.sqrt(float(np.linalg.det(jac))),5),
                angle=round(math.degrees(math.atan2(float(jac[1,0]),float(jac[0,0]))),3))


def fit(a,b):
    # Simplicity first. Only test more freedom when appreciable residual remains.
    dx,dy=np.median(b-a,axis=0)
    best=None
    for kind in ("translation","similarity","affine","projective"):
        if kind=="translation":
            mat=np.array([[1.,0.,dx],[0.,1.,dy],[0.,0.,1.]])
        elif kind=="projective":
            if len(a)<26:
                continue
            mat,_=cv.findHomography(a,b,cv.RANSAC,2.,maxIters=360,confidence=.99)
        else:
            solve=cv.estimateAffinePartial2D if kind=="similarity" else cv.estimateAffine2D
            affine,_=solve(a,b,method=cv.RANSAC,ransacReprojThreshold=2.,maxIters=360,confidence=.99)
            mat=None if affine is None else np.vstack([affine,[0.,0.,1.]])
        if mat is None or not np.isfinite(mat).all():
            continue
        denom=GRID@mat[2,:2]+mat[2,2]
        if denom.min()<.3 or denom.max()>3:
            continue
        err=np.linalg.norm(warp(mat,a)-b,axis=1)
        ok=err<=2
        n=int(ok.sum())
        fraction=n/len(a)
        if n<12 or fraction<.55 or (kind=="projective" and n<20):
            continue
        p,q=a[ok],b[ok]
        cover=min(len(np.unique(bins(z))) for z in (p,q))
        footprint=min(cv.contourArea(cv.convexHull(z)) for z in (p,q))/(H*W)
        if cover<6 or footprint<.09:
            continue
        info=descriptor(mat)
        if not info:
            continue
        error=float(np.median(err[ok]))
        score=fraction-.12*error
        if best is None or score>best[0]+.048:
            delta=q-p
            direction=np.linalg.norm(np.mean(delta,axis=0))/max(.001,float(np.mean(np.linalg.norm(delta,axis=1))))
            best=(score,mat,dict(model=kind,inliers=n,ratio=round(fraction,3),cells=cover,
                  area=round(footprint,3),error=round(error,3),direction=round(float(direction),3),**info))
        if fraction>=.92 and error<.48:
            break
    return best[1:] if best else (None,dict(reason="distribution"))


class Frame:
    def __init__(self,gray,pov=False,boxes=()):
        self.gray=gray
        self.pov=pov
        self.boxes=boxes
        self.points=None

    def corners(self):
        if self.points is None:
            self.points=select(self.gray,background(self.pov,self.boxes))
        return self.points


def estimate(first,last,tracks=None):
    p=first.corners()
    data=dict(points=len(p),kept=0)
    if len(p)<16:
        return None,dict(data,reason="sparse")
    opts=dict(winSize=(19,19),maxLevel=3,
              criteria=(cv.TERM_CRITERIA_EPS|cv.TERM_CRITERIA_COUNT,22,.02))
    q,ok,err=cv.calcOpticalFlowPyrLK(first.gray,last.gray,p,None,**opts)
    good=(ok.ravel()!=0)&(err.ravel()<24)&inside(q)
    p,q=p[good],q[good]
    if len(q):
        mask=background(last.pov,last.boxes)
        usable=mask[q[:,1].astype(int),q[:,0].astype(int)]>0
        p,q=p[usable],q[usable]
    if len(q):
        back,ok,_=cv.calcOpticalFlowPyrLK(last.gray,first.gray,q,None,**opts)
        valid=(ok.ravel()!=0)&(np.linalg.norm(p-back,axis=1)<1.5)
        p,q=p[valid],q[valid]
    data.update(kept=len(p),retention=round(len(p)/data["points"],3))
    if len(p)<12 or data["retention"]<.18:
        return None,dict(data,reason="lost")
    mat,stats=fit(p,q)
    if mat is not None and tracks is not None:
        # Keep evidence in source coordinates, including points LK dropped.
        good=np.linalg.norm(warp(mat,p)-q,axis=1)<=2
        tracks.extend((first.corners(),p[good]))
    return mat,dict(data,**stats)
