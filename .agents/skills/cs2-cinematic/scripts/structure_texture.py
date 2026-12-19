"""D2: texture pyramid and spatially verified planar feature support."""
import math
from collections import Counter

import cv2 as cv
import numpy as np

from structure_scan import analyze, edge_black, edge_windows, measure
from cutlist import require


def pyramid(gray):
    levels = []
    for _ in range(3):
        # Mean absolute band-pass response at 1x, 1/2x and 1/4x.
        low = cv.pyrDown(gray)
        high = cv.absdiff(gray,cv.pyrUp(low,dstsize=gray.shape[::-1]))
        levels.append(round(cv.mean(high)[0],3))
        gray = low
    return levels


_dy,_dx = np.mgrid[:29,-48:49]
PERIODS = (_dy[_dx**2+_dy**2>=36],_dx[_dx**2+_dy**2>=36])


def repetition(gray):
    # Off-centre autocorrelation of band-pass texture. Padding prevents
    # wrap-around matches in the shift range under examination.
    small = cv.pyrDown(gray).astype(np.float32)
    high = small-cv.GaussianBlur(small,(9,9),2)
    padded = cv.copyMakeBorder(high,0,57,0,144,cv.BORDER_CONSTANT,value=0)
    freq = cv.dft(padded,flags=cv.DFT_COMPLEX_OUTPUT)
    corr = cv.idft(cv.mulSpectrums(freq,freq,0,conjB=True),
                   flags=cv.DFT_REAL_OUTPUT|cv.DFT_SCALE)
    if corr[0,0]<small.size*2:
        return 0.
    return round(float(corr[PERIODS].max()/corr[0,0]),4)


def cells(p):
    if not len(p):
        return set()
    x,y = np.floor(p/np.float32([60,54])).astype(int).T
    return set((8*y+x).tolist())


def features(gray, detector):
    # Peripheral scene support is a proxy for background, never an actor mask.
    mask = np.full_like(gray,255)
    mask[:45,350:] = 0  # kill feed
    mask[130:141,235:246] = 0  # crosshair
    keys,desc = detector.detectAndCompute(gray,mask)
    points = np.float32([k.pt for k in keys]).reshape(-1,2)
    bins = sorted(cells(points))
    rim = [b for b in bins if b//8 in (0,4) or b%8 in (0,7)]
    return (points,desc),dict(points=len(points),occupied=bins,peripheral=rim)


def fit_plane(previous,current):
    a,ad = previous
    b,bd = current
    if min(len(a),len(b))<20 or ad is None or bd is None:
        return dict(state="sparse")
    matcher = cv.BFMatcher(cv.NORM_HAMMING)
    matches = matcher.knnMatch(ad,bd,k=2)
    back = {m.queryIdx:m.trainIdx for m in matcher.match(bd,ad)}
    pairs = [(m.queryIdx,m.trainIdx) for m,n in matches
             if m.distance<.76*n.distance and back.get(m.trainIdx)==m.queryIdx]
    if len(pairs)<12:
        return dict(state="few_matches",matches=len(pairs))
    x,y = zip(*pairs)
    src,dst = a[list(x)],b[list(y)]
    mat,mask = cv.findHomography(src,dst,cv.RANSAC,2.5,maxIters=500,confidence=.99)
    if mat is None or mask is None or not np.isfinite(mat).all():
        return dict(state="unstable",matches=len(pairs))
    good = mask.ravel()!=0
    p,q = src[good],dst[good]
    support = len(p)/len(pairs)
    coverage = min(len(cells(p)),len(cells(q)))
    result = dict(state="limited",matches=len(pairs),inliers=len(p),
                  ratio=round(support,3),coverage=coverage)
    result["peripheral_inliers"] = min(sum(b//8 in (0,4) or b%8 in (0,7)
                                          for b in cells(z)) for z in (p,q))
    if len(p)<12 or coverage<6 or support<.55:
        return result
    # Reject concentrated or degenerate fits. Scale is local to the matched
    # footprint. A homography alone cannot establish a wall or scene depth.
    footprint = min(cv.contourArea(cv.convexHull(z)) for z in (p,q))/(480*270)
    result["footprint"] = round(footprint,3)
    if footprint<.095:
        return result
    centre = p.mean(axis=0)
    tri = np.float32([centre,centre+[10,0],centre+[0,10]])
    h,u,v = cv.perspectiveTransform(tri[None],mat)[0]
    jac = np.column_stack([u-h,v-h])/10
    if not np.isfinite(jac).all():
        return result
    det = np.linalg.det(jac)
    if not .04<float(det)<25 or np.linalg.cond(jac)>3:
        return result
    result.update(state="supported",scale=round(math.sqrt(float(det)),4))
    return result


def evaluate(samples):
    point_counts = np.array([s["points"] for s in samples])
    bands = np.array([s["bands"] for s in samples])
    baseline = np.median(bands,axis=0)
    normal_repeat = float(np.median([s["repetition"] for s in samples]))
    density = float(np.median(point_counts))
    spread = float(np.median([len(s["occupied"]) for s in samples]))
    for s in samples:
        fit = s.get("plane",{})
        flags = []
        fine,_,coarse = s["bands"]
        if (density>=60 and spread>=10 and s["points"]<density*.3
                and len(s["occupied"])<spread*.55):
            flags.append("feature_loss")
        if baseline[0]>=1.3 and fine<.4*baseline[0] and coarse<.7*baseline[2]:
            flags.append("texture_loss")
        if s["repetition"]>max(.6,normal_repeat+.28):
            flags.append("repeated_texture")
        if (fit.get("state")=="supported" and fit["scale"]>1.18
                and fit["ratio"]>=.68 and fit["coverage"]>=8):
            flags.append("expansion")
        s["signals"] = flags
    return dict(count=len(samples),median_bands=baseline.tolist(),median_features=density,
                median_repetition=normal_repeat,
                planes=dict(Counter(s["plane"]["state"] for s in samples if "plane" in s)),
                counts=dict(Counter(k for s in samples for k in s["signals"])),samples=samples)


class Scanner:
    """One instance per contiguous edit segment. Do not carry state across a cut."""
    def __init__(self, first, count, fps):
        require(first>=0 and count>0 and fps in (240,480),"画面检测区间无效。")
        self.first,self.count,self.fps = first,count,fps
        self.previous = self.reference = None
        self.rows,self.tiles,self.samples = [],[],[]
        self.edge_hits = []
        self.detector = cv.ORB_create(nfeatures=640,edgeThreshold=12,fastThreshold=10)

    def add(self, raw, image):
        require(raw==self.first+len(self.rows) and raw<self.first+self.count
                and image.shape==(270,480,3) and image.dtype==np.uint8,"原片帧号或尺寸不匹配。")
        row,tiles,self.previous = measure(image,self.previous)
        hit = edge_black(image,row)
        if hit:
            self.edge_hits.append((raw,hit))
        self.rows.append(row)
        self.tiles.append(tiles)
        n = raw-self.first
        # Always inspect the boundaries and abrupt changes, including a single frame.
        if (n%(self.fps//30) and n!=self.count-1 and row["change"]<15
                and np.count_nonzero(tiles[4]>30)<4):
            return
        gray = cv.cvtColor(image,cv.COLOR_BGR2GRAY)
        desc,stats = features(gray,self.detector)
        sample = dict(raw=raw,bands=pyramid(gray),repetition=repetition(gray),**stats)
        if self.reference is not None:
            ref,prior = self.reference
            sample.update(reference=ref,plane=fit_plane(prior,desc))
        if n%(self.fps//30)==0:
            self.reference = raw,desc
        self.samples.append(sample)

    def finish(self):
        require(len(self.rows)==self.count,"未扫描全部入剪原片帧。")
        d1 = analyze(self.rows,self.tiles,self.fps,self.first)
        d1["edge_black"] = edge_windows(self.edge_hits,self.fps)
        return dict(d1=d1,d2=evaluate(self.samples))
