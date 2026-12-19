"""Offline camera clearance estimates. World units, not engine collision queries."""
import math
from collections import Counter
from dataclasses import dataclass

import director
import projection
from cutlist import RATE, require

# Proxy parameters, independent of the projection denominator guard.
NEAR_DISTANCE = 4.
STEP = 2.
TURN = 4.
MAX_DEPTH = 11
MAX_SAMPLES = 120000


def body_parts(state):
    origin, yaw, duck = state
    def pt(height, advance=0, side=0):
        return director.move(origin, yaw or 0, advance, height, side)
    hip = 33-13*duck
    shoulder = 51-15*duck
    head = pt(63-17*duck, 5 if yaw is not None else 0)
    yield "head", head, head, 7.5
    if yaw is None:
        # Rotationally symmetric fallback. No artificial left/right orientation.
        yield "shoulders", pt(shoulder), pt(shoulder), 14.
        yield "torso", pt(hip), pt(shoulder), 11.
        yield "legs", pt(6), pt(hip), 10.
        return
    yield "shoulders", pt(shoulder,2,-9), pt(shoulder,2,9), 6.5
    yield "torso", pt(hip), pt(shoulder,2), 10.
    for sign in (-1,1):
        knee = pt(16,3+5*duck,sign*5)
        yield "legs", pt(hip,0,sign*4), knee, 5.5
        yield "legs", knee, pt(5,2,sign*6), 5.


def point_distance(point, a, b):
    axis = [v-u for u,v in zip(a,b)]
    length2 = sum(v*v for v in axis)
    if not length2:
        return math.dist(point,a)
    t = sum((p-u)*v for p,u,v in zip(point,a,axis))/length2
    return math.dist(point,director.mix(a,b,min(1.,max(0.,t))))


def rectangle_distance(a,b,half):
    """Exact segment-to-rectangle distance in camera coordinates (rectangle at z=0).
    Split at each slab edge. Within a span the squared distance is quadratic.
    """
    d = [v-u for u,v in zip(a,b)]
    knots = {0.,1.}
    for x,v,h in zip(a,d,half):
        if v:
            for limit in (-h,h):
                t = (limit-x)/v
                if 0<t<1:
                    knots.add(t)
    knots = sorted(knots)
    best = math.inf
    for lo,hi in zip(knots,knots[1:]):
        active = []
        for x,v,h in zip(a,d,half):
            mid = x+v*(lo+hi)/2
            if abs(mid)>h:
                active.append((x-math.copysign(h,mid),v))
        norm = sum(v*v for _,v in active)
        t = max(lo,min(hi,-sum(x*v for x,v in active)/norm)) if norm else lo
        best = min(best,sum((x+v*t)**2 for x,v in active))
    return math.sqrt(best)


def near_rect(camera, depth=NEAR_DISTANCE):
    scale = depth/(2*camera.focal)
    return (projection.WIDTH*scale,projection.HEIGHT*scale,0.)


def to_local(cam, p):
    v = [x-y for x,y in zip(p,cam.eye)]
    result = [sum(a*b for a,b in zip(v,axis)) for axis in cam.axes]
    result[2] -= NEAR_DISTANCE
    return result


def body_clearance(camera, state, buffer):
    """Separate centre penetration, approximate clipping and margin."""
    half = near_rect(camera)
    reach = math.hypot(*half,NEAR_DISTANCE)
    nearest = (math.inf,"")
    plane = (math.inf,"")
    for name,a,b,radius in body_parts(state):
        gap = point_distance(camera.eye,a,b)-radius
        nearest = min(nearest,(gap,name))
        if gap<=reach:
            distance = rectangle_distance(to_local(camera,a),to_local(camera,b),half)-radius
            plane = min(plane,(distance,name))
    gap, part = nearest
    status = ("inside_proxy" if gap<=0 else "near_clip" if plane[0]<=0
              else "margin" if gap<buffer else "clear")
    result = dict(state=status,part=part,gap=round(gap,4))
    if plane[0]<=0:
        result.update(clip_part=plane[1],clip_gap=round(plane[0],4))
    if state[1] is None:
        result["approx_yaw"] = True
    return result


def margin(shot, choice):
    move = (choice.get("camera") or {}).get("move")
    if move=="match" or shot["kind"] in ("finish","ally_fall"):
        return 4.
    if shot["kind"]=="shoulder" or move=="shoulder":
        return 6.
    return 10.


class Ground:
    """Preserve a supported storey through overlaps. Never infer solid walls."""
    def __init__(self, floor):
        self.floor = floor
        self.previous = None

    def probe(self, eye):
        if self.floor is None:
            return dict(state="no_mesh")
        x,y,z = eye
        # Query the interpolated surface at exact XY, not rounded grid vertices.
        levels = []
        for h in sorted(self.floor.heights(x,y)):
            if not levels or h-levels[-1]>.5:
                levels.append(h)
        old, self.previous = self.previous, None
        if not levels:
            return dict(state="off_mesh")
        if old is not None:
            ox,oy,oh = old
            # Small steps/slopes are plausible, switching decks in place is not.
            compatible = [h for h in levels if abs(h-oh)<=4+1.5*math.hypot(x-ox,y-oy)]
            if not compatible:
                return dict(state="discontinuity", levels=len(levels))
            levels_here = compatible
        else:
            # Keep slightly negative clearance testable. A distant overhead
            # walkway is not evidence that a camera below it is underground.
            levels_here = [h for h in levels if z-h>=-12]
            if not levels_here:
                return dict(state="unresolved",levels=len(levels))
        if len(levels_here)!=1:
            return dict(state="ambiguous",levels=len(levels))
        h = levels_here[0]
        self.previous = (x,y,h)
        gap = z-h
        status = ("below" if gap<0 else "grazing" if gap<=2 else "close" if gap<=6
                  else "low" if gap<=12 else "clear")
        return dict(state=status,height=round(h,4),gap=round(gap,4),levels=len(levels))

@dataclass
class Pose:
    tick: float
    eye: list
    direction: list
    fov: float
    roll: float
    actors: dict
    held: bool


def pose(keys, tracks, gap, t):
    eye,aim,fov = director.pose(keys,t)
    a,b,u = director.segment(keys,t)
    roll = a["roll"]+(b["roll"]-a["roll"])*u
    return Pose(t, eye, [x-y for x,y in zip(aim,eye)], fov, roll,
                {role:projection.sample(points,t,gap) for role,points in tracks.items()},
                t<keys[0]["tick"] or t>keys[-1]["tick"])


def needs_split(a,b):
    speed = math.dist(a.eye,b.eye)
    if speed>STEP or abs(a.roll-b.roll)>TURN or abs(a.fov-b.fov)>TURN:
        return True
    lengths = math.hypot(*a.direction)*math.hypot(*b.direction)
    if lengths and sum(x*y for x,y in zip(a.direction,b.direction)) < lengths*math.cos(math.radians(TURN)):
        return True
    if (min(math.hypot(*a.direction),math.hypot(*b.direction))>projection.NEAR
            and point_distance((0,0,0),a.direction,b.direction)<=projection.NEAR):
        return True
    # Close to vertical the view vector can turn very little while the
    # horizontal image axes flip. Wide-angle zoom can also sweep a corner fast.
    yaw = [math.degrees(math.atan2(v[1],v[0])) for v in (a.direction,b.direction)]
    if abs(director.angle(*yaw))>TURN and all(math.hypot(*v[:2])>projection.NEAR
                                            for v in (a.direction,b.direction)):
        return True
    zoom = abs(math.tan(math.radians(a.fov/2))-math.tan(math.radians(b.fov/2)))
    if speed+zoom*NEAR_DISTANCE*math.hypot(projection.WIDTH/projection.HEIGHT,1)/projection.FOV_ASPECT>STEP:
        return True
    for key,(s,_) in a.actors.items():
        other = b.actors[key][0]
        if s is None or other is None:
            continue
        travel = math.dist(s[0],other[0])+20*abs(s[2]-other[2])
        if s[1] is not None and other[1] is not None:
            travel += 12*math.radians(abs(director.angle(s[1],other[1])))
        if travel+speed>STEP:
            return True
    return False


def samples(shot,keys,frames):
    # Base grid preserves every actual raw frame, plus camera and actor knots.
    # Extra substeps are estimates, never recorded frames.
    tracks = projection.tracks(shot)
    gap = max(12,2*math.ceil((shot["out_tick"]-shot["in_tick"])/180))
    lo,hi = min(frames),max(frames)
    times = set(frames)
    for rows in [keys,*tracks.values()]:
        times.update(p["tick"] for p in rows if lo<=p["tick"]<=hi)
    def at(t):
        return pose(keys,tracks,gap,t)
    def refine(left,right,depth):
        if needs_split(left,right):
            if depth>=MAX_DEPTH:
                yield right,True
                return
            mid = at((left.tick+right.tick)/2)
            yield from refine(left,mid,depth+1)
            yield from refine(mid,right,depth+1)
        else:
            yield right,False
    previous = None
    for t in sorted(times):
        current = at(t)
        if previous is not None:
            yield from refine(previous,current,0)
        else:
            yield current,False
        previous = current


def observe(p,ground,buffer):
    aim = [x+y for x,y in zip(p.eye,p.direction)]
    valid = math.hypot(*p.direction)>projection.NEAR
    camera = projection.Camera(p.eye,aim,p.fov,p.roll) if valid else None
    actors = {}
    for role,(state,reason) in p.actors.items():
        if reason:
            actors[role] = dict(state=reason)
        elif camera:
            actors[role] = body_clearance(camera,state,buffer)
        else:
            actors[role] = dict(state="no_direction")
    return dict(ground=ground.probe(p.eye),actors=actors,valid=valid)


def base_grid(shot, segment=None):
    if segment is None:
        return dict.fromkeys(range(shot["in_tick"],shot["out_tick"]+1))
    require(segment["mode"]=="recorded" and segment["shot"]==shot["id"]
            and segment["fps"] in (240,480) and segment["count"]>0,
            "几何复核需要同镜头的有效实录区间。")
    return {segment["origin"]+n*RATE/segment["fps"]:n
            for n in range(segment["first"],segment["first"]+segment["count"])}


def check_path(shot,choice,keys,floor,segment=None):
    frames = base_grid(shot,segment)
    ground = Ground(floor)
    buffer = margin(shot,choice)
    events = []
    opened = {}
    minimum = {}
    counts = Counter()
    def add(key,details):
        status = details["state"]
        gap = details.get("gap")
        label = key+"."+status
        counts[label] += 1
        if gap is not None and (key not in minimum or minimum[key]["gap"]>gap):
            minimum[key] = dict(point,**details)
        if status=="clear":
            return
        # Run length is expressed as sample count, not duration or exposure.
        active.add(label)
        if label not in opened:
            item = dict(label=label,first=point,samples=0,base=0)
            events.append(item)
            opened[label] = item
        item = opened[label]
        item["last"] = point
        item["samples"] += 1
        item["base"] += int(base)
        if gap is not None and ("worst" not in item or gap<item["worst"]["gap"]):
            item["worst"] = dict(point,**details)
        if "clip_gap" in details and ("clip" not in item or details["clip_gap"]<item["clip"]["clip_gap"]):
            item["clip"] = dict(point,**details)
    checked = 0
    for i,(p,limited) in enumerate(samples(shot,keys,frames)):
        if i>=MAX_SAMPLES:
            counts["path.limit"] += 1
            break
        checked += 1
        active = set()
        base = p.tick in frames
        point = dict(tick=round(p.tick,7),xyz=[round(x,3) for x in p.eye])
        if base:
            counts["base"] += 1
            if segment:
                point["raw"] = frames[p.tick]
        else:
            point["intermediate"] = True
        detail = observe(p,ground,buffer)
        add("ground",detail["ground"])
        if detail["ground"].get("levels",0)>1:
            counts["multi_level"] += 1
        for role,result in detail["actors"].items():
            add(role,result)
            if result.get("approx_yaw"):
                counts[role+".estimated_yaw"] += 1
        if limited:
            add("path",dict(state="resolution_limit"))
        if not detail["valid"]:
            add("path",dict(state="no_direction"))
        if p.held:
            add("path",dict(state="held"))
        for label in list(opened):
            if label not in active:
                del opened[label]
    return dict(shot=shot["id"],kind=shot["kind"],move=(choice.get("camera") or {}).get("move"),
                purpose=choice.get("purpose",""),margin=buffer,expected=len(frames),
                checked=checked,extra=checked-counts["base"],counts=dict(counts),
                complete=counts["base"]==len(frames) and not counts["path.resolution_limit"]
                         and not counts["path.limit"] and not counts["path.no_direction"],
                minimum=minimum,events=events)
