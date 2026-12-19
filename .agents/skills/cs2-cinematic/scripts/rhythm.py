"""Offline action analysis and event-protected time mapping for 64 tick demos."""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from itertools import groupby
from pathlib import Path
import math
import subprocess as sp

import numpy as np

from cutlist import FPS, RATE, require
from demo_index import UTIL, fingerprint

PROFILE = "match-motion/2"


def turn(a, b):
    """Signed shortest arc, including yaw wrap at ±180 degrees."""
    return (b - a + 180) % 360 - 180


def nearest(tick, sorted_ticks):
    i = bisect_right(sorted_ticks, tick)
    return min((abs(tick - t) for t in sorted_ticks[max(0, i-1):i+1]), default=math.inf)


def classify(samples, fire, utility, hurt):
    """Label observed actions. These are motion cues, not a claim about intent."""
    result = {}
    last_fast = -100
    last_move = -100
    for t, row in sorted(samples.items()):
        prev = samples.get(t-1)
        if not prev or not row.is_alive or not prev.is_alive:
            continue
        dy = turn(prev.yaw, row.yaw)
        dp = row.pitch - prev.pitch
        omega = math.hypot(dy, dp)*RATE
        speed = math.hypot(row.X-prev.X, row.Y-prev.Y)*RATE
        if not math.isfinite(omega+speed) or speed > 750:
            continue
        if speed > 105:
            last_move = t
        if omega > 180:
            last_fast = t
        after = bisect_right(fire, t)
        firing = nearest(t, fire) <= 3
        burst = (after > 0 and after < len(fire) and fire[after]-fire[after-1] <= 12)
        if nearest(t, utility) <= 6:
            label = "utility"
        elif burst or firing:
            # A fast crossing between shots is a transfer candidate, not a speed-up.
            if burst and omega > 120:
                label = "transfer"
            elif burst or (after >= 2 and fire[after-1]-fire[after-2] <= 12):
                label = "spray"
            else:
                label = "fire"
        elif nearest(t, hurt) <= 4:
            label = "hurt"
        elif row.active_weapon_name != prev.active_weapon_name:
            label = "switch"
        elif omega > 200:
            label = "flick" if after < len(fire) and fire[after]-t <= 12 else "turn"
        elif speed < 45 and (t-last_move <= 6 or t-last_fast <= 6):
            label = "settle"
        elif speed > 160:
            label = "run"
        elif speed > 40:
            label = "move"
        elif omega > 30:
            label = "aim"
        else:
            label = "hold"
        result[t] = (label, omega, speed)
    return result


def analyze(plan, path):
    from demoparser2 import DemoParser
    require(fingerprint(path) == plan["sha256"], "节奏分析的 Demo 与计划不一致。")
    pid = int(plan["player"]["id"])
    require(pid > 0 and plan["tick_rate"] == RATE, "需要可识别的选手 ID 和 64 tick 录像。")
    lo = max(0, min(s["in_tick"] for s in plan["shots"])-32)
    hi = max(s["out_tick"] for s in plan["shots"])+32
    require(0 <= lo < hi < 10**7 and hi-lo <= 64*600, "节奏分析时间范围异常。")
    parser = DemoParser(str(path))
    fields = ["X", "Y", "Z", "yaw", "pitch", "is_alive", "active_weapon_name"]
    df = parser.parse_ticks(fields, players=[pid], ticks=list(range(lo, hi+1)))
    rows = {int(x.tick): x for x in df.itertuples() if str(x.steamid) == str(pid)}
    require(len(rows) >= 2, "未找到该选手的逐 tick 数据。")

    def events(kind):
        frame = parser.parse_event(kind)
        if frame.empty:
            return []
        return [r for r in frame.itertuples()
                if str(r.user_steamid) == str(pid) and lo <= r.tick <= hi]

    fire, utility = [], []
    for e in events("weapon_fire"):
        name = str(e.weapon).removeprefix("weapon_")
        if name in UTIL:
            utility.append(int(e.tick))
        elif not name.startswith(("knife", "bayonet")):
            fire.append(int(e.tick))
    hurt = sorted(int(e.tick) for e in events("player_hurt"))
    fire.sort()
    utility.sort()
    actions = classify(rows, fire, utility, hurt)
    require(actions, "未找到连续的视角轨迹。")
    locks = [(t, "fire", 7, 13) for t in fire]
    locks += [(t, "utility", 6, 10) for t in utility]
    locks += [(t, "hurt", 4, 6) for t in hurt]
    locks += [(t, "switch", 3, 6) for t, a in actions.items() if a[0] == "switch"]
    locks += [(e["tick"], "kill", 7, 12) for e in plan["kills"]]
    sound_events = {"flashbang_detonate", "hegrenade_detonate", "smokegrenade_detonate",
                    "bomb_planted", "bomb_begindefuse", "bomb_defused", "inferno_startburn"}
    locks += [(e["tick"], e["kind"], 4, 10) for e in plan["events"] if e["kind"] in sound_events]
    return actions, sorted(locks), plan["kills"][-1]["tick"]


def motion(media, item, first, count):
    """Low-resolution image change is a brake on acceleration, never a speed estimate."""
    rate = item["fps"]
    raw = sp.check_output([media/"ffmpeg.exe", "-v", "error", "-nostdin", "-xerror",
                           "-ss", str(first/rate), "-threads", "4", "-i", Path(item["path"])/"video.mp4",
                           "-t", str(count/rate), "-an", "-vf", "fps=120,scale=160:90:flags=area",
                           "-pix_fmt", "gray", "-f", "rawvideo", "-"], timeout=150)
    z = np.frombuffer(raw, np.uint8).reshape(-1, 90, 160)
    require(len(z) >= 4 and abs(len(z)-count*120/rate) < 2, "画面运动分析采样不完整。")
    from directional import translation
    flow = translation(z) if item.get("kind") in ("pov","rotate","approach","runner","shoulder") else None
    z = z[1::4, 12:53, 14:146].astype(np.int16)
    delta = np.abs(np.diff(z, axis=0)).mean((1, 2))
    return np.interp((np.arange(count)+.5)*30/rate, np.arange(1, len(z)), delta), flow


def smooth(v, radius):
    w = np.hanning(2*radius+1)
    return np.convolve(np.pad(v, radius, mode="edge"), w/w.sum(), mode="valid")


def invert(speeds, rate, locked):
    """Convert source time to output exposure edges. Absorb rounding outside gunfire."""
    dt = FPS/rate / speeds
    n = max(1, round(float(dt.sum())))
    free = (~locked).astype(float)
    free = free * smooth(free, max(2, round(.06*rate)))
    if free.sum() >= rate*.09:
        dt += (n-dt.sum())*free/free.sum()
    else:
        dt *= n/dt.sum()
    pace = np.r_[0., dt.cumsum()]
    edges = np.interp(np.arange(n+1), pace, np.arange(len(pace)))
    edges[-1] = len(speeds)
    require(np.all((np.diff(edges) >= 1) & (np.diff(edges) < 14)), "动态采样超出快门范围。")
    return edges

class Rhythm:
    def __init__(self, plan, path, media):
        self.actions, self.locks, self.last = analyze(plan, path)
        self.media = media

    def curve(self, item, first, count, start, kind, hits, context=None):
        rate = item["fps"]
        measures = motion(self.media, item, first, count)
        change, flow = measures if isinstance(measures,tuple) else (measures,None)
        offset, duration, pieces, incoming = context or (0., count/rate, 1, None)
        elapsed = offset + (np.arange(count)+.5)/rate
        distance = np.minimum(elapsed,duration-elapsed)
        ticks = start + (np.arange(count)+.5)*RATE/rate
        stop = start + count*RATE/rate
        track = [self.actions.get(round(t), ("unknown", 0, 0)) for t in ticks]
        labels = [a[0] for a in track]
        ranges = []
        for label, group in groupby(enumerate(labels), lambda p: p[1]):
            group = list(group)
            ranges.append([label, round(float(ticks[group[0][0]]), 2),
                           round(float(ticks[group[-1][0]]+RATE/rate), 2)])
        if "flight" in item.get("post",{}):
            import flight
            require(kind=="rotate" and not hits and pieces==1,"穿梭不能覆盖主视角连杀或跨镜拼接。")
            edges,guards,points,locked=flight.exposures(item,start,count,self.locks)
            return self.describe(item,kind,edges,guards,points,locked,track,ranges,change,flow)
        if kind == "pov":
            # Keep the real aim, brake a naturally fast flick. Compress only its approach.
            require(labels.count("unknown") < count*.2, "第一人称轨迹不足，请核对选手和原片起点。")
            def pace(action):
                label, omega, speed = action
                if label == "turn":
                    return 1.65 if omega < 440 else 1.
                if label == "run":
                    return 1.7 if omega < 60 else 1.32
                if label == "move":
                    return 1.28
                if label == "hold":
                    return 1.14
                return 1.
            base = np.array([pace(a) for a in track])
        else:
            # Third-person camera speed is independent of the player's look angles.
            base = np.full(count, {"rotate": 1.70, "approach": 1.28, "opponent": 1.25,
                                   "objective": 1.26, "runner": 1.10, "finish": 1.,
                                   "identity": 1., "clutch": 1.06}.get(kind, 1.0))
            if kind=="finish":
                base -= .19*np.clip((elapsed/duration-.35)/.45,0,1)
        # Only allow a short slow tail after the final firefight.
        tail = hits and self.last in hits
        if tail:
            fire = [t for t, name, _, _ in self.locks if name == "fire" and self.last <= t < stop]
            limit = max([self.last, *fire])+14
            if stop-limit > 7:
                base[ticks >= max(limit, stop-15)] = .74

        params = item.get("post",{})
        if "pace" in params:
            progress, length = item["shot_clock"]
            x,y = zip(*params["pace"])
            base = np.interp((progress+(np.arange(count)+.5)/rate)/length,x,y)
        guards = []
        locked = np.zeros(count, dtype=bool)
        points = []
        # An off-camera weapon change gets a sound anchor, not a visual speed reset.
        locks = []
        for t, name, pre, post in self.locks:
            if name=="switch" and kind=="rotate" and pieces>1:
                if start <= t < stop:
                    points.append([name,t])
                    a = round((t-start)*48000/RATE)
                    guards.append([max(0,a-48),min(round(count*48000/rate),a+48)])
                continue
            locks.append((t,name,pre,post))
            if t+post < start or t-pre >= stop:
                continue
            if start <= t < stop:
                points.append([name, t])
            # Exact source samples for audio crossfades, including bursts crossing a cut.
            a = max(0, round((t-pre-start)*48000/RATE))
            b = min(round(count*48000/rate), round((t+post-start)*48000/RATE))
            if b > a:
                guards.append([a, b])
            locked |= (ticks >= t-pre) & (ticks <= t+post)
        if kind=="rotate" and pieces>1:
            # A few busy frames near a splice must not reset an entire camera move.
            brake = smooth(change,round(.18*rate))
            base = np.minimum(base, 1 + np.clip((48-brake)/23,0,1)*.85)
        else:
            base = np.minimum(base, 1 + np.clip((32-change)/20, 0, 1)*1.2)
        base[locked] = 1.
        speed = smooth(base, round(.115*rate))
        # Ease into the protected plateau and into adjacent cuts, no speed jump.
        ramp = {"rotate":.88,"objective":.45,"finish":.32,"clutch":.35}.get(kind,.14)
        margin = distance/min(ramp,duration*.48)
        if incoming == "shoulder" and kind == "pov":
            # A cut from a 1x shoulder camera into a moving POV inherits its entry speed.
            margin = np.minimum(margin, (elapsed-offset)/.12)
        for t, _, pre, post in locks:
            if t+post+10 > start and t-pre-10 < stop:
                margin = np.minimum(margin, np.maximum(t-pre-ticks, ticks-t-post)/(RATE*.11))
        z = np.clip(margin, 0, 1)
        speed = 1 + (speed-1)*(.5-.5*np.cos(np.pi*z))
        edges = invert(speed, rate, locked)
        return self.describe(item,kind,edges,guards,points,locked,track,ranges,change,flow)

    @staticmethod
    def describe(item,kind,edges,guards,points,locked,track,ranges,change,flow):
        rate=item["fps"]
        params=item.get("post",{})
        actual = np.diff(edges)*FPS/rate
        stats = dict(actions=ranges, events=points, guards=sorted(guards),
                     peak_deg_s=round(float(max(v[1] for v in track)), 2),
                     change_p90=round(float(np.percentile(change, 90)), 2),
                     low=round(float(actual.min()), 4), high=round(float(actual.max()), 4),
                     slow_frames=int((actual < .95).sum()), fast_frames=int((actual > 1.05).sum()))
        from directional import vectors
        stats["vectors"] = vectors(flow,edges,rate,kind,locked,params.get("motion",1.))
        return edges.tolist(), stats

    def summary(self, clips):
        from sequence import review
        return dict(profile=PROFILE, source="demo+image", audio="native-pcm",
                    cuts=review(clips), motion_frames=sum(len(c["rhythm"]["vectors"]) for c in clips),
                    actions=dict(Counter(v[0] for v in self.actions.values())),
                    fast_frames=sum(c["rhythm"]["fast_frames"] for c in clips),
                    slow_frames=sum(c["rhythm"]["slow_frames"] for c in clips))
