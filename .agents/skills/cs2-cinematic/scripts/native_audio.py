"""Native-rate stereo edits. No time stretching, replacement effects or pitch shifts."""
from __future__ import annotations
import math

import numpy as np

from cutlist import require

SR = 48000
STEP = 400


def merge(guards):
    intervals = []
    for lo, hi in sorted(guards):
        if intervals and lo <= intervals[-1][1]:
            intervals[-1][1] = max(intervals[-1][1], hi)
        else:
            intervals.append([lo, hi])
    return intervals


def natural(src, edges, guards, events, measured=None):
    """Map source samples to output samples by 1x islands separated by quiet edits."""
    out_len = (len(edges)-1)*STEP
    require(len(src) == round(edges[-1]) and edges[0] == 0 and
            np.all(np.diff(edges)>0), "原声音频与曝光时间不匹配。")
    grid = np.arange(len(edges))*STEP
    def to_out(x):
        return float(np.interp(x, edges, grid))
    def offset(y):
        return round(float(np.interp(y, grid, edges))-y)

    measured=measured or {}
    # A mark is a reviewed attack in the raw WAV paired with a visible output frame.
    # Split only explicitly measured, separated attacks in genuinely slowed footage.
    for (kind,tick,x),(attack,frame) in measured.items():
        require(kind=="fire" and (kind,tick,x) in events and 0<=attack<len(src)
                and 0<=frame<out_len and abs(attack-x)<=3840 and abs(frame-to_out(x))<=2400,
                "声画标记越界或偏离真实开火太远，请重新核对原片。")
        peak=np.max(np.abs(src[attack:min(len(src),attack+480)]))
        require(peak>.0005, "标记处没有可用原声。")
    # Each protected interval has exactly one offset. Avoid splitting continuous sprays.
    islands = []
    for a, b in merge(guards):
        l, r = round(to_out(a)), round(to_out(b))
        if r <= l:
            continue
        d = round((a-l+b-r)/2)
        marks=sorted((attack,frame) for (_,_,x),(attack,frame) in measured.items() if a<=x<=b)
        if marks:
            d=round(float(np.median([s-v for s,v in marks])))
            if len(marks)>1 and any(abs(s-v-d)>STEP//2 for s,v in marks):
                require(all(e in measured for e in events if a<=e[2]<=b) and
                        all(y-x>=2400 and w-v>=y-x for (x,v),(y,w) in zip(marks,marks[1:]))
                        and all(abs(to_out(y)-to_out(x))>=1.05*(y-x)
                                for (x,_),(y,_) in zip(marks,marks[1:])),
                        "连射无法安全分开，请确认每发起音和画面或减小变速。")
                for i,(s,v) in enumerate(marks):
                    left=max(0,v-(max(144,s-a) if i==0 else 144))
                    right=min(out_len,v+(max(480,b-s) if i==len(marks)-1 else 1200))
                    require(not islands or left>=islands[-1][1],"实测枪声与相邻动作重叠。")
                    islands.append((left,right,s-v))
                continue
            l=min(l,min(v for _,v in marks)-96)
            r=max(r,max(v for _,v in marks)+480)
            l,r=max(0,l),min(out_len,r)
        require(not islands or l>=islands[-1][1],"声画修正挤占相邻交火，请缩减慢动作。")
        islands.append((l, r, d))
    joins = []
    # Additional native-rate snippets keep long runs near the visual timeline.
    anchors = []
    prev = 0
    for l, r, d in islands + [(out_len, out_len, len(src)-out_len)]:
        if l-prev > SR*.44 and offset(l) > offset(prev):
            segments = math.ceil((l-prev)/(.48*SR))
            for i in range(segments):
                y = round(prev+(i+.5)*(l-prev)/segments)
                anchors.append((y, y, offset(y)))
        if r > l:
            anchors.append((l, r, d))
        prev = r
    if not anchors:
        anchors = [(0, 0, 0)]
    anchors = [(0, 0, 0), *anchors, (out_len, out_len, len(src)-out_len)]
    # A negative offset change adds quiet time. Never replay the same transient.
    result = np.zeros((out_len, 2), np.float32)
    def copy(a, b, d, gain=None):
        lo, hi = max(a, -d), min(b, len(src)-d)
        if hi <= lo:
            return
        x = src[lo+d:hi+d]
        if gain is not None:
            x = x*gain[lo-a:hi-a, None]
        result[lo:hi] += x

    def energy(y, d):
        q = src[max(y+d-480, 0):max(y+d+480, 0):4]
        return float(np.mean(q*q)) if len(q) else 1.

    cursor = 0
    for (_, a, left), (b, _, right) in zip(anchors, anchors[1:]):
        if left == right:
            continue
        require(a <= b, "原声保护区间重叠。")
        pad = max(0, left-right)
        width = min(1680, max(0, (b-a-pad)//3))
        if width < 12:
            copy(cursor, a, left)
            cursor = a
            joins.append([a, a, right-left])
            continue
        # Search a bounded zone in the inactive span for a low energy crossfade.
        low, high = a+width, b-width-pad
        mid = (low+high)//2
        if right > left:
            mid = min(np.linspace(low, high, 13).astype(int).tolist(),
                      key=lambda y: energy(y, left)+energy(y, right)
                      +.00005*((y-mid)/max(1, high-low))**2)
        copy(cursor, mid-width, left)
        if pad:
            # Put extra quiet time at the boundary or in a single gap, never pulse it.
            if a == 0:
                mid = width
            elif b == out_len:
                mid = b-pad-width
            gain = np.sin(np.linspace(0, np.pi/2, width, dtype=np.float32))**2
            copy(mid-width, mid, left, gain[::-1])
            copy(mid+pad, mid+pad+width, right, gain)
        else:
            gain = np.sin(np.linspace(0, np.pi/2, width*2, dtype=np.float32))**2
            copy(mid-width, mid+width, left, 1-gain)
            copy(mid-width, mid+width, right, gain)
        cursor = mid+pad+width
        joins.append([mid-width, cursor, right-left])
    copy(cursor, out_len, anchors[-1][2])

    audit = []
    for kind, tick, x in events:
        mark=measured.get((kind,tick,x))
        original=x
        x,visual=mark if mark else (x,to_out(x))
        island = next(((a,b,d) for a,b,d in islands if a-1 <= visual <= b+1), None)
        require(island is not None, "事件未受原声保护。")
        a, b, d = island
        heard = x-d
        require(abs(heard-visual) <= STEP/2+1, "声音映射偏差超过半帧。")
        audit.append(dict(kind=kind, tick=tick, source_sample=round(x), clock_sample=round(original),
                          basis="reviewed" if mark else "tick",
                          picture_sample=round(visual), sound_sample=round(heard),
                          error_ms=round((heard-visual)/48, 4)))
    return result, dict(events=audit, joins=joins, islands=islands)


def contiguous(clips):
    groups = []
    for c in clips:
        prev = groups[-1][-1] if groups else None
        if (prev and prev.get("section")==c.get("section")
                and prev["path"] == c["path"] and prev["fps"] == c["fps"]
                and prev["first"]+prev["count"] == c["first"]):
            groups[-1].append(c)
        else:
            groups.append([c])
    return groups


def _natural_tail(src, samples, log, start):
    """Use one uninterrupted 1x release after the final protected shot, even in slow motion."""
    fires = [e["sound_sample"] for e in log["events"]
             if e["kind"] == "fire" and e["sound_sample"] >= start]
    note = log["tail_audio"] = dict(mode="natural")
    if not fires:
        note["status"] = "no_fire"
        return
    last = max(fires)
    # A later switch, utility action or other protected event owns its sync point.
    if any(e["sound_sample"] > last for e in log["events"]):
        note["status"] = "later_event"
        return
    lo, end, offset = log["islands"][-1]
    if not lo-1 <= last <= end+1:
        note["status"] = "later_guard"
        return
    # End before the usual round call; the first 120 ms and the entire burst stay untouched.
    stop = min(len(samples), len(src)-offset, last+round(.375*SR))
    fade = max(end, last+round(.12*SR), stop-round(.20*SR))
    if stop-fade < 480 or end+offset < 0:
        note["status"] = "short_tail"
        return
    samples[end:stop] = src[end+offset:stop+offset]
    samples[fade:stop] *= np.cos(np.linspace(0, math.pi/2, stop-fade))[:,None]**2
    samples[stop:] = 0
    # The length of the slow-motion hold is not a reason to cue the end of this take twice.
    log["joins"] = [j for j in log["joins"] if j[0] < end]
    note.update(status="applied", fire=last, start=end, offset=offset, fade=fade, stop=stop)


def group_track(src, group, *, terminal=True):
    guards, events, grids = [], [], [np.array([0.])]
    k = 0
    measured={}
    for c in group:
        step = SR//c["fps"]
        grids.append(k+np.asarray(c["edges"][1:])*step)
        guards.extend([a+k,b+k] for a,b in c["rhythm"]["guards"])
        events.extend((name,t,k+(t-c["lo"])*SR/64) for name,t in c["rhythm"]["events"])
        for m in c.get("post",{}).get("fires",[]):
            require(0<=m["frame"]<c["n"] and 0<=m["sample"]<step*c["count"],"标记不在本镜内。")
            key=("fire",m["tick"],k+(m["tick"]-c["lo"])*SR/64)
            measured[key]=(k+m["sample"],(c["a"]-group[0]["a"]+m["frame"])*STEP)
        k += step*c["count"]
    samples, log = natural(src, np.concatenate(grids), guards, events, measured)
    if terminal and group[-1].get("post",{}).get("tail_audio") == "natural":
        _natural_tail(src, samples, log, (group[-1]["a"]-group[0]["a"])*STEP)
    log.update(start_frame=group[0]["a"], shots=[c["shot"] for c in group],
               frames=len(samples)//STEP, first=group[0]["first"], fps=group[0]["fps"])
    return samples, log


def room_tone(track, clips, logs, read):
    """Crossfade a manually auditioned, quiet region once. Never guess or loop it."""
    for c in clips:
        spec=c.get("post",{}).get("ambience")
        if not spec:
            continue
        donors=[v for v in clips if v["shot"]==spec["shot"] and v["kind"]=="pov"]
        require(len(donors)==1 and sum(v["shot"]==c["shot"] for v in clips)==1,
                "环境声需明确对应单条主视角原片与目标镜头。")
        donor=donors[0]
        seconds=(spec["start_tick"]-donor["origin"])/64
        n=spec["ms"]*48
        require(seconds>=0 and n<=c["n"]*STEP, "底声超出原片或镜头长度。")
        pcm=read(donor,seconds,n)
        require(pcm.shape==(n,2) and np.isfinite(pcm).all() and
                1e-6<float(np.sqrt(np.mean(pcm**2)))<.005 and float(np.abs(pcm).max())<.03,
                "底声片段不足、过响或静音，请重新试听同场环境声。")
        bed=pcm*10**(spec["gain_db"]/20)
        require(np.max(np.abs(bed))<.05,"底声过强，请降低增益。")
        ramp=min(n//3,16000)
        bed[:ramp]*=np.sin(np.linspace(0,math.pi/2,ramp))[:,None]**2
        bed[-480:]*=np.cos(np.linspace(0,math.pi/2,480))[:,None]**2
        end=c["b"]*STEP
        track[end-n:end]+=bed
        row=next(g for g in logs if c["shot"] in g["shots"])
        row.setdefault("ambience",{})[c["shot"]]=dict(spec,samples=n)


def apply_levels(track, clips, logs):
    """Gain only. A multi-piece shot has one envelope, with room left for event tails."""
    if not any(c["post"].get("gain_db") or c["post"].get("fade_ms") for c in clips):
        return
    from itertools import groupby
    events = [r["start_frame"]*STEP+e["sound_sample"] for r in logs for e in r["events"]]
    previous = 1.
    for sid, parts in groupby(clips,key=lambda c:c["shot"]):
        parts = list(parts)
        post = parts[0]["post"]
        a,b = parts[0]["a"]*STEP,parts[-1]["b"]*STEP
        gain = 10**(post.get("gain_db",0)/20)
        level = np.full(b-a,gain,dtype=np.float32)
        ramp = min(len(level)//2,480)
        if ramp and a and gain!=previous:
            level[:ramp] = np.linspace(previous,gain,ramp)
        last = max((i+5760 for i in events if a-5760<=i<b),default=a)
        fade = min(post.get("fade_ms",0)*48,b-max(a+ramp,last))
        if fade >= 480:
            level[-fade:] *= np.cos(np.linspace(0,math.pi/2,fade))
        previous = float(level[-1])
        track[a:b] *= level[:,None]
        for r in logs:
            if sid in r["shots"]:
                r.setdefault("levels",{})[sid] = dict(gain_db=post.get("gain_db",0),
                                                      fade_samples=fade if fade>=480 else 0)


def duck_replays(groups, chunks, logs):
    """Choose the primary shot. An authored perspective replay keeps its own spatial audio."""
    by_tick = {}
    for i, (clips, log) in enumerate(zip(groups, logs)):
        # Prefer the angle inside an uninterrupted spray over a time-shifted insert.
        section = clips[0].get("section")
        follows = (i > 0 and groups[i-1][-1].get("section")==section
                   and abs(groups[i-1][-1]["hi"]-clips[0]["lo"]) <= 1)
        leads = (i+1 < len(groups) and groups[i+1][0].get("section")==section
                 and abs(clips[-1]["hi"]-groups[i+1][0]["lo"]) <= 1)
        for e in log["events"]:
            if e["kind"] != "fire":
                continue
            t = e["tick"]
            c = next(c for c in clips if c["lo"] <= t < c["hi"])
            perspective = c.get("post", {}).get("replay_audio") == "perspective"
            rank = (not perspective, bool(c["hits"]), c["kind"] == "pov", int(follows)+int(leads), -i)
            by_tick.setdefault((section,t), []).append((rank, i, e, perspective))
    for entries in by_tick.values():
        owner = max(entries, key=lambda x: x[0])[1]
        for _, i, e, perspective in entries:
            e["primary"] = i == owner
            if perspective and not e["primary"]:
                e["replay_audio"] = "perspective"
    for audio, log in zip(chunks, logs):
        shots = [e for e in log["events"] if e["kind"] == "fire"]
        keep = [e["sound_sample"] for e in shots if e["primary"] or e.get("replay_audio") == "perspective"]
        gain = np.ones(len(audio), np.float32)
        for e in shots:
            if e["primary"] or e.get("replay_audio") == "perspective":
                continue
            t = e["sound_sample"]
            # Attenuate the duplicate together with its tail. Leave a little ambience.
            a = max([0, t-2900] + [x+1200 for x in keep if x < t])
            b = min([len(audio), t+11000] + [x-800 for x in keep if x > t])
            if b <= a:
                continue
            pos = np.arange(a, b)
            ramp = np.minimum((pos-a)/1200 if a else 1, (b-pos)/2400 if b<len(audio) else 1)
            gain[a:b] = np.minimum(gain[a:b], .024+.976*np.cos(np.minimum(1,ramp)*np.pi/2)**2)
        audio *= gain[:, None]
