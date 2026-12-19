"""02-B2. Image evidence near a projected actor, in unmodified source pixels."""
from collections import Counter
import math
import cv2 as cv
import numpy as np


SIZE = (1920, 1080)
SUPPORTED = ("located", "tracked")


def xy(point):
    return [round(float(v), 2) for v in point]


def prior(target):
    if target["state"] not in ("inside", "partial"):
        return None
    marks = target["marks"]
    if not marks.get("head") or not marks.get("chest"):
        return None
    center = np.array(marks["head"], float)
    radius = .33 * float(np.linalg.norm(center - marks["chest"]))
    if not 4 <= radius <= 360 or not np.all((center >= 0) & (center < SIZE)):
        return None
    return center, radius


# Search a fixed-size patch in units of estimated head radius. Score an arc
# above and beside the head, leaving the neck open. No team/skin colour key.
Y, X = np.mgrid[-12:13, -16:17]
DIRECTIONS = np.linspace(-math.pi, 0, 9)
ARC = np.stack([np.cos(DIRECTIONS), 1.18*np.sin(DIRECTIONS)], axis=1)


def locate(gray, center, radius, prediction=None):
    # Eight analysis pixels per radius. Never fabricate contour evidence at a border.
    scale = radius / 8
    transform = np.array([[scale, 0, center[0]-32*scale], [0, scale, center[1]-32*scale]])
    patch = cv.warpAffine(gray, transform, (65, 65), flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP,
                          borderMode=cv.BORDER_REPLICATE)
    patch = cv.GaussianBlur(patch, (5, 5), 1.1).astype(np.float32)
    def arc(k):
        dx, dy = np.rint(ARC*k).astype(int).T
        return patch[Y[..., None]+32+dy, X[..., None]+32+dx]
    inside = (arc(4)+arc(6))*.5
    outside = (arc(10)+arc(12))*.5
    delta = outside-inside
    # Require support across different sides; a single long edge is insufficient.
    sides = delta.reshape(*X.shape, 3, 3).mean(axis=3)
    support = np.maximum.reduce([np.clip(sign*sides/42, 0, 1).mean(axis=2)*.55 +
                                 np.clip(sign*sides/25, 0, 1).min(axis=2)*.45 for sign in (1, -1)])
    edge = np.minimum(np.abs(arc(10)-arc(7))/60, 1).mean(axis=2)
    score = .8*support + .2*edge
    dist = np.hypot(X, Y)/8
    # A bright sleeve below the projected head can supply a much stronger
    # contour than a partially covered helmet. Avoid reseeding on the torso.
    rank = score - .16*dist - .26*np.maximum(0, Y/8-.4)
    if prediction is not None:
        dx, dy = (prediction-center)/scale
        rank -= .21*np.hypot(X-dx, Y-dy)/8
    xs, ys = center[0] + X*scale, center[1] + Y*scale
    valid = ((xs >= radius) & (xs < gray.shape[1]-radius)
             & (ys >= 1.18*radius) & (ys < gray.shape[0]-.6*radius)
             & (dist <= 1.7) & (Y <= 6))
    rank[~valid] = -10
    j, i = np.unravel_index(rank.argmax(), rank.shape)
    point = np.array([xs[j, i], ys[j, i]])
    other = rank[np.hypot(X-X[j,i], Y-Y[j,i]) > 10].max()
    margin = float(rank[j,i]-other)
    quality = float(score[j,i]) if valid[j,i] else 0.
    ok = quality >= (.29 if prediction is not None else .52) and rank[j,i] >= .14 and margin >= .045
    return point, quality, ok


def features(gray, point, radius):
    x, y = np.rint(point).astype(int)
    # At long range include a narrow band of collar around the tiny helmet.
    r = max(4, round(radius * (1.4 if radius < 10 else 1.)))
    left, top = max(0, x-r), max(0, y-r)
    crop = gray[top:y+r+1, left:x+r+1]
    mask = np.zeros_like(crop)
    cv.circle(mask, (x-left, y-top), r, 255, -1)
    pts = cv.goodFeaturesToTrack(crop, 60, .008, max(2., radius*.13), mask=mask)
    return None if pts is None else pts + np.float32([left, top])


def flow(last, gray, center, radius):
    prev, point, old_r, pts, old_center = last
    if pts is None or len(pts) < 5 or not .75 < radius/old_r < 1.33:
        return None, 0
    window = int(max(4, min(14, radius*.45)))*2+1
    params = dict(winSize=(window, window), maxLevel=3)
    nxt, good, err = cv.calcOpticalFlowPyrLK(prev, gray, pts, None, **params)
    back, rev, _ = cv.calcOpticalFlowPyrLK(gray, prev, nxt, None, **params)
    valid = ((good & rev).ravel().astype(bool) & (err.ravel() < 24)
             & (np.linalg.norm((back-pts)[:,0], axis=1) < 1.4))
    a, b = pts[valid,0], nxt[valid,0]
    if len(a) < 5:
        return None, 0
    mat, inliers = cv.estimateAffinePartial2D(a, b, method=cv.RANSAC,
                                              ransacReprojThreshold=max(1.4, radius*.06))
    if mat is None:
        return None, 0
    count = int(inliers.sum())
    if count < max(5, .52*len(pts)) or not .78 < math.hypot(*mat[0,:2]) < 1.25:
        return None, count
    if np.linalg.norm(np.ptp(a[inliers.ravel()!=0], axis=0)) < .6*old_r:
        return None, count
    estimate = mat @ np.r_[point, 1.]
    expected = center + (point-old_center)*radius/old_r
    if (np.linalg.norm(estimate-expected) > max(4., radius*.68)
            or np.linalg.norm(estimate-center) > radius*1.8
            or not np.all((estimate >= 0) & (estimate < gray.shape[::-1]))):
        return None, count
    return estimate, count


class Tracker:
    def __init__(self, fps, scale):
        self.fps, self.scale = fps, scale
        self.reset()

    def reset(self):
        self.last = self.anchor = None
        self.template = None
        self.offset = self.last_raw = self.motion_ref = None

    def step(self, gray, hint, raw):
        center, radius = hint[0]*self.scale, hint[1]*self.scale
        estimate, count = flow(self.last, gray, center, radius) if self.last else (None, 0)
        point, score, accepted = locate(gray, center, radius, estimate)
        info = dict(contour=round(score, 3), inliers=count)
        if estimate is not None and accepted and np.linalg.norm(point-estimate) > .78*radius:
            self.last = None
            return dict(state="uncertain", reason="disagreement", **info)
        if accepted:
            self.anchor = raw
        if estimate is not None and raw-self.anchor <= self.fps*.12:
            point = .82*estimate+.18*point if accepted else estimate
            state = "tracked"
        elif accepted:
            state = "located"
        else:
            self.last = None
            return dict(state="uncertain", reason="weak_evidence", **info)
        offset = (point-center)/radius
        if state == "tracked":
            base, origin, frame = self.motion_ref
            if (np.linalg.norm(center-origin) > .5*radius
                    and np.linalg.norm(point-base) < .12*radius):
                self.reset()
                return dict(state="uncertain", reason="static_patch", **info)
            if raw-frame > .1*self.fps:
                self.motion_ref = point, center, raw
        if (state == "located" and self.offset is not None
                and np.linalg.norm(offset-self.offset) > .85
                and (raw-self.last_raw < .06*self.fps or score < .75)):
            self.last = None
            return dict(state="uncertain", reason="seed_jump", **info)
        x, y = np.rint(point).astype(int)
        d = max(2, round(.5*radius))
        core = gray[max(0,y-d):y+d, max(0,x-d):x+d]
        tone = np.percentile(core, [20, 50])
        fresh = (state == "located" and self.last_raw is not None and raw-self.last_raw > .1*self.fps
                 and score >= .8 and np.linalg.norm(offset) < .85)
        if fresh:
            self.template = None
        if self.template is not None and np.max(np.abs(tone-self.template)) > 46:
            # A stable flow can follow a crossing arm or a wall instead.
            # Keep the reference until a gap or a strong new central seed.
            self.last = None
            return dict(state="uncertain", reason="appearance_change", **info)
        pts = features(gray, point, radius)
        if state == "located" and (pts is None or len(pts) < 4
                or np.min(np.ptp(pts[:,0], axis=0)) < radius*.45):
            self.last = None
            return dict(state="uncertain", reason="weak_texture", **info)
        if score >= .72 and accepted and radius >= 10:
            if self.template is None:
                self.template = tone
            elif state == "tracked":
                self.template = .97*self.template+.03*tone
        self.offset = offset
        self.last_raw = raw
        if state == "located":
            self.motion_ref = point, center, raw
        self.last = gray, point, radius, pts, center
        return dict(state=state, head=xy(point/self.scale), **info)


def schedule(segment, hints):
    # Preserve exact event and review frames. Densify small or rapidly moving targets.
    first, fps = segment["first"], segment["fps"]
    frames = segment["frames"]
    wanted = {frames[s["local"]]["raw"] for s in segment.get("samples", [])}
    wanted.update(f["raw"] for f in frames if f["frame"] in segment["events"].values())
    event = (segment["event_tick"]-segment["origin"])*fps/64
    previous = None
    for i, hint in enumerate(hints):
        raw = first+i
        if hint is None:
            previous = None
            continue
        center, radius = hint
        near = abs(event-raw) <= fps*.08
        hz = fps if radius < 10 else 120 if near else 60
        if (previous is None or raw-previous >= max(1, fps//hz) or i+1 == len(hints)
                or hints[i+1] is None or np.linalg.norm(center-hints[previous-first][0]) > radius*.23
                or raw in wanted):
            previous = raw
            yield raw


def reject_static(rows, hints, fps):
    """Revisit short seed bursts after a stationary lock becomes observable."""
    chain = []
    rejected = False
    for i, row in enumerate(rows):
        if row["state"] == "unsampled":
            continue
        if rejected and row["state"] == "tracked":
            row.pop("head")
            row.update(state="uncertain", reason="static_patch")
            continue
        rejected = False
        if row["state"] == "located":
            chain.clear()
        if row["state"] in SUPPORTED:
            chain.append(i)
        if chain:
            start = chain[0]
            if i-start <= fps*.12 and hints[i] is not None:
                radius = hints[start][1]
                expected = np.linalg.norm(hints[i][0]-hints[start][0])
                movement = max(np.linalg.norm(np.subtract(rows[j]["head"], rows[start]["head"]))
                               for j in chain)
                if (row.get("reason") == "static_patch"
                        or (expected > 1.25*radius and movement < .33*radius)):
                    rejected = True
                    for j in chain:
                        rows[j].pop("head")
                        rows[j].update(state="uncertain", reason="static_patch")
                    chain.clear()
        if row["state"] not in SUPPORTED:
            chain.clear()


def interpolate(rows, hints, fps):
    # Never bridge a rejected measurement or a reseed. Interpolate residuals, not pixels.
    start = None
    for i, row in enumerate(rows):
        if row["state"] == "unsampled":
            continue
        if row["state"] == "tracked" and start is not None and 1 < i-start <= fps/30:
            a = np.array(rows[start]["head"])-hints[start][0]
            b = np.array(row["head"])-hints[i][0]
            for k in range(start+1, i):
                pred = hints[k][0]+a+(b-a)*((k-start)/(i-start))
                if np.all((pred >= 0) & (pred < SIZE)):
                    rows[k].update(state="interpolated", head=xy(pred))
        start = i if row["state"] in SUPPORTED else None


def track(segment, images):
    projections = segment["raw_projection"]
    hints = [prior(p["target"]) for p in projections]
    wanted = set(schedule(segment, hints))
    scale = 1. if any(h and h[1]<22 for h in hints) else .5
    tracker = Tracker(segment["fps"], scale)
    rows = []
    for i, hint in enumerate(hints):
        raw = segment["first"]+i
        if hint is None:
            tracker.reset()
            status = projections[i]["target"]["state"]
            data = dict(state="excluded", reason="invalid_head" if status in ("inside","partial") else status)
        elif raw in wanted:
            gray = images(raw)
            if scale != 1:
                gray = cv.resize(gray, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
            data = tracker.step(gray, hint, raw)
        else:
            data = dict(state="unsampled")
        rows.append(dict(raw=raw, **data))
    reject_static(rows, hints, segment["fps"])
    interpolate(rows, hints, segment["fps"])
    for row, hint in zip(rows, hints):
        if hint is not None:
            center, radius = hint
            row.update(prior=xy(center), radius=round(radius, 2))
            if "head" in row:
                x, y = row["head"]
                row["roi"] = xy(np.maximum([0, 0], [x-radius, y-1.18*radius])) + xy(
                    np.minimum(SIZE, [x+radius, y+1.18*radius]))
    return dict(scale=scale, counts=dict(Counter(r["state"] for r in rows)), rows=rows)
