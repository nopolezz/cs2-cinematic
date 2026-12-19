"""D1: independent, full-rate, shot-local visual structure measurements."""
from collections import Counter

import cv2 as cv
import numpy as np

from cutlist import require


def edge_black(image, row):
    """Largest high-contrast black shape touching the active image boundary."""
    # The 320px histogram is only a cheap gate. Keep boxes on the 480px grid
    # shared by optical flow. A static obstruction can be present from frame 0.
    if not .018 <= row["dark"] <= .60 or row["luma"] < 40:
        return None
    gray = cv.cvtColor(image,cv.COLOR_BGR2GRAY)
    left,top,width,height = cv.boundingRect(cv.inRange(gray,16,255))
    active = gray[top:top+height,left:left+width]  # trim flat letter/pillarboxing
    if active.size < .45*gray.size:
        return None
    mask = cv.morphologyEx(cv.inRange(active,0,8),cv.MORPH_OPEN,None)
    _,labels,stats,_ = cv.connectedComponentsWithStats(mask)
    best = None
    for i,item in enumerate(stats[1:],1):
        x,y,w,h,size = map(int,item)
        if (size < .025*gray.size or min(x,y,width-x-w,height-y-h)>1
                or not .1*width <= w < .95*width or not .1*height <= h < .95*height
                or size < .18*w*h or (best and size <= best[0])):
            continue
        region = cv.compare(labels,i,cv.CMP_EQ)
        rim = cv.subtract(cv.dilate(region,None,iterations=3),region)
        if cv.mean(active,mask=region)[0] > 4 or cv.mean(active,mask=rim)[0] < 36:
            continue
        a,b = left+x,top+y
        best = size,[a,b,a+w,b+h]
    if best:
        return dict(area=round(best[0]/gray.size,5),box=best[1])


def edge_windows(hits, fps):
    """Require a spatially continuous region for at least 125 ms, never across cuts."""
    windows = []
    previous = None
    for raw,hit in hits:
        linked = False
        if previous and raw == windows[-1]["last"]+1:
            a,b,r,d = previous
            x,y,u,v = hit["box"]
            shared = max(0,min(r,u)-max(a,x))*max(0,min(d,v)-max(b,y))
            linked = shared >= .4*max((r-a)*(d-b),(u-x)*(v-y))
        if not linked:
            windows.append(dict(start=raw,peak=raw,samples=0,**hit))
        current = windows[-1]
        current["last"] = raw
        current["samples"] += 1
        if hit["area"]>current["area"]:
            current.update(peak=raw,**hit)
        previous = hit["box"]
    return [w for w in windows if w["samples"]>=fps//8]


def grid(plane):
    # 8 x 5, row-major. No overlap, including the image borders.
    return cv.resize(plane.astype(np.float32, copy=False),(8,5),interpolation=cv.INTER_AREA).ravel()


def measure(image, previous):
    # Input is an ungraded 480x270 frame, shared with D2.
    small = cv.resize(image,(320,180),interpolation=cv.INTER_AREA)
    gray = cv.cvtColor(small,cv.COLOR_BGR2GRAY)
    x = cv.Sobel(gray,cv.CV_16S,1,0,ksize=3)
    y = cv.Sobel(gray,cv.CV_16S,0,1,ksize=3)
    mag = cv.addWeighted(cv.convertScaleAbs(x),.5,cv.convertScaleAbs(y),.5,0)
    edges = grid(mag>36)
    detail = grid(cv.convertScaleAbs(cv.Laplacian(gray,cv.CV_16S)))
    luma = grid(gray)
    variance = np.maximum(0,grid(np.square(gray,dtype=np.float32))-luma*luma)
    counts = cv.calcHist([gray],[0],None,[64],[0,256]).ravel()
    prob = counts[counts>0]/gray.size
    colors = cv.calcHist([small],[0,1,2],None,[8]*3,[0,256]*3)
    if previous is None:
        delta = np.zeros(40,np.float32)
    else:
        delta = grid(cv.transform(cv.absdiff(small,previous),np.float32([[.25,.5,.25]])))
    row = dict(entropy=float(-np.dot(prob,np.log2(prob))), color=float(colors.max()/gray.size),
               luma=float(luma.mean()), dark=cv.countNonZero(cv.inRange(gray,0,7))/gray.size,
               white=cv.countNonZero(cv.inRange(gray,248,255))/gray.size,
               edge=float(edges.mean()), detail=float(detail.mean()), change=float(delta.mean()),
               flat=float(np.mean((variance<16)&(edges<.012))))
    return row, np.stack((luma,edges,detail,np.sqrt(variance),delta)), small


def baseline(data, fps):
    # Robust, centred local windows. Compute quantiles at 12 Hz and extend to
    # the enclosing block, bounding memory even on long 480 fps captures.
    stride = max(1,fps//12)
    mid = np.empty_like(data)
    mad = np.empty_like(data)
    for i in range(0,len(data),stride):
        centre = i+min(stride,len(data)-i)//2
        window = data[max(0,centre-fps//4):centre+fps//4+1]
        m = np.median(window,axis=0)
        mid[i:i+stride] = m
        mad[i:i+stride] = np.median(np.abs(window-m),axis=0)
    return mid,mad


def metrics(row):
    return {key:round(float(value),4) for key,value in row.items()}


def analyze(rows, tiles, fps, first):
    require(len(rows)==len(tiles)>0 and fps in (240,480),"缺少逐帧数据或帧率异常。")
    vals = np.array([list(r.values()) for r in rows],np.float32)
    names = list(rows[0])
    med,dev = baseline(vals,fps)
    base,noise = baseline(np.asarray(tiles),fps)
    flags = []
    for i,row in enumerate(rows):
        m = dict(zip(names,med[i]))
        d = dict(zip(names,dev[i]))
        luma,edges,detail,contrast,delta = tiles[i]
        codes = []
        blank = False
        if row["dark"]>.985:
            codes.append("black")
            blank = True
        elif row["white"]>.985:
            codes.append("white")
            blank = True
        elif row["flat"]>=.88 and (row["entropy"]<1.6 or row["color"]>.88):
            codes.append("uniform")
            blank = True
        # Both an absolute drop and a departure from this shot's variability.
        if (not blank and row["entropy"]<m["entropy"]-max(.85,5*d["entropy"])
                and row["edge"]<.42*m["edge"] and row["detail"]<.55*m["detail"]):
            codes.append("collapse")
        jump = i>0 and row["change"]>max(16.,m["change"]+7*d["change"],3*m["change"])
        if jump and np.count_nonzero(delta>18)>=18 and not blank:
            codes.append("jump")
        # Look for sudden, localized replacement by a flat patch. Suppress
        # unfounded statements about permanently flat regions or a normal pan.
        # A Sobel response on the outline of a blank 40x36 tile can cover
        # several percent of the tile even when its interior is constant.
        lost = ((contrast<5)&(edges<.11)&(base[i,3]>10)&(base[i,1]>.04)
                &(base[i,3]-contrast>4*noise[i,3]))
        shift = np.abs(luma-base[i,0])>np.maximum(20,5*noise[i,0])
        sudden = delta>np.maximum(28,base[i,4]+7*noise[i,4])
        local = lost & (shift|sudden)
        mask = local.reshape(5,8)
        adjacent = (mask[1:] & mask[:-1]).any() or (mask[:,1:] & mask[:,:-1]).any()
        if not codes and adjacent and (sudden&local).any():
            codes.append("patch")
        if codes:
            cells = local if "patch" in codes else delta>18 if "jump" in codes else (edges<.014)
            flags.append(dict(raw=first+i,codes=codes,tiles=np.flatnonzero(cells).tolist(),
                              metrics=metrics(row),median=metrics(m),mad=metrics(d)))
    return dict(count=len(rows),median=metrics(dict(zip(names,np.median(vals,axis=0)))),
                counts=dict(Counter(code for f in flags for code in f["codes"])),flags=flags)
