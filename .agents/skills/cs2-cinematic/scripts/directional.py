"""Estimate background translation on a reduced 120 Hz plate, within a shot only."""
import numpy as np


def translation(images):
    # Three overlapping patches above the gun. Reject weak, mismatched or aliased peaks.
    n = len(images)
    result = np.zeros((n-1,2))
    window = np.outer(np.hanning(48),np.hanning(96)).astype(np.float32)
    for start in range(0,n-1,96):
        chunk = images[start:start+97]
        tiles = np.stack([chunk[:,14:62,x:x+96] for x in (3,32,61)],axis=1).astype(np.float32)
        spec = np.fft.rfft2((tiles-tiles.mean((-1,-2),keepdims=True))*window,axes=(-2,-1))
        cross = spec[1:]*spec[:-1].conj()
        mag = np.abs(cross)
        corr = np.fft.irfft2(cross/(mag+.003*mag.mean((-2,-1),keepdims=True)+1e-7),
                             s=(48,96),axes=(-2,-1))
        h = len(corr)
        y,x = np.unravel_index(corr.reshape(h,3,-1).argmax(-1),(48,96))
        i,j = np.indices((h,3))
        peak = corr[i,j,y,x]
        def sub(a,b):
            return .5*(a-b)/(a+b-2*peak-1e-7)
        dx = (x+48)%96-48+sub(corr[i,j,y,(x-1)%96],corr[i,j,y,(x+1)%96])
        dy = (y+24)%48-24+sub(corr[i,j,(y-1)%48,x],corr[i,j,(y+1)%48,x])
        v = np.stack((dx,dy),axis=2)
        center = np.median(v,axis=1)
        speed = np.linalg.norm(center,axis=1)
        agree = (np.linalg.norm(v-center[:,None],axis=2)<(.8+.24*speed[:,None])) & (peak>.105)
        ok = (agree.sum(axis=1)>=2) & (speed<21) & (speed>.52)
        result[start:start+h][ok] = center[ok]*12
    return result


def vectors(flow, edges, rate, kind, locked, strength=1.):
    """Sparse [frame, x, y] half-lengths in output pixels, quantized at 0.1 px."""
    if flow is None or kind not in ("pov","rotate","approach","runner","shoulder"):
        return []
    position = .5*(edges[1:]+edges[:-1])
    clock = position*120/rate
    v = np.stack([np.interp(clock, np.arange(1,len(flow)+1), axis, left=0, right=0)
                  for axis in flow.T],axis=1)
    v *= (np.diff(edges)*120/rate)[:,None]
    # A reversal cancels the impulse. Never borrow a vector across a cut or dropout.
    filt = (.25*v[:-2]+.5*v[1:-1]+.25*v[2:])
    good = (v[1:-1]*filt).sum(1)>0
    v[1:-1] = filt*good[:,None]
    v[[0,-1]] = 0
    speed = np.linalg.norm(v,axis=1)
    active = locked[np.minimum(position.astype(int),len(locked)-1)]
    # Additional spatial blur only. Temporal integration is independent.
    radius = np.minimum(np.maximum(speed-10,0)*.25*strength, 14 if kind=="pov" else 9)
    radius[active] *= .26
    amp = v * (radius/np.maximum(speed,1))[:,None]
    return [[int(k),round(float(amp[k,0]),1),round(float(amp[k,1]),1)]
            for k in np.flatnonzero(radius>=.8)]
