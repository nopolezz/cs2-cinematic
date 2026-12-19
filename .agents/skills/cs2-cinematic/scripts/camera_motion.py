"""01-B. Compile an explicit director move into world-space HLAE keys, offline."""
from __future__ import annotations

from copy import deepcopy
import math

import director as d


def preset(label, angle, distance, height, fov, slide=0, follow=1, aim=47):
    return dict(label=label, angle=angle, distance=distance, height=height, fov=fov,
                slide=slide, follow=follow, aim=aim, roll=[0, 0], side="auto", ease="smooth")


# Angles are relative to the shot axis. Heights are in game units above the anchor.
MOVES = {
    "follow": preset("斜后方跟随", [137, 137], [155, 128], [50, 45], [65, 58], 20, .96),
    "truck": preset("侧向横移", [92, 92], [142, 142], [54, 52], [61, 57], 58, .77),
    "low": preset("低位侧移", [43, 43], [160, 145], [21, 29], [64, 58], 42, .8, 39),
    "shoulder": preset("越肩推进", [157, 163], [115, 84], [67, 63], [71, 64], aim=56),
    "orbit": preset("环绕", [82, 18], [129, 129], [53, 53], [57, 57]),
    "spiral": preset("螺旋推进", [74, 16], [171, 99], [78, 48], [66, 50]),
    "push": preset("正侧面缓推", [19, 19], [95, 65], [56, 59], [49, 38], aim=58),
    "pull": preset("拉远", [24, 24], [85, 179], [54, 72], [49, 68]),
    "reaction": preset("反应近景", [26, 20], [113, 88], [55, 56], [55, 46], 12, .97, 56),
    "two_shot": preset("低位同框", [9, 9], [157, 142], [14, 19], [65, 59], 16, aim=45),
    "whip": preset("甩镜交接", [149, 149], [112, 112], [57, 58], [69, 73], 18),
    "match": preset("越肩接第一人称", [153, 175], [118, 46], [68, 64], [63, 84], aim=57),
}
DEFAULTS = dict(ally_fall="truck", opponent="shoulder", clutch="low", identity="orbit",
                shoulder="shoulder", flash_low="two_shot", blinded="reaction", runner="low",
                rotate="follow", objective="push", finish="push", approach="low", reverse="reaction",
                switch="truck", utility="two_shot")
TUNING = dict(ally_fall=dict(angle=[119, 119], slide=43, follow=.7),
              runner=dict(angle=[27, 27], slide=56, follow=.38),
              objective=dict(aim=34, height=[43, 39], distance=[118, 93], fov=[61, 54]),
              finish=dict(aim=60, distance=[78, 54], fov=[41, 33]),
              switch=dict(aim=51, angle=[64, 64], distance=[109, 91], slide=21, follow=.97))
RANGES = dict(distance=(28, 800), height=(4, 320), fov=(15, 125),
              angle=(-360, 360), roll=(-30, 30))
SINGLE = dict(follow=(0, 1), aim_follow=(0, 1), slide=(-350, 350), aim=(8, 76), sway=(0, 2))


def ensure(condition, reason):
    if not condition:
        raise ValueError(reason)


def settings(s, spec, digest=None):
    sid, kind = s["id"], s["kind"]
    ensure(kind != "pov" and isinstance(spec, dict) and spec, sid+" 第一人称不设置机位，第三人称参数不能为空。")
    if spec.get("move") == "locked":
        import capture
        ensure(set(spec)=={"move","sha256","shot","keys"} and spec["shot"]==sid
               and spec["sha256"]==digest, sid+" 锁定机位来源或字段不匹配。")
        keys = capture.camera(spec["keys"], None, s["in_tick"], s["out_tick"]+1)
        ensure(keys[0]["tick"]==s["in_tick"] and keys[-1]["tick"]==s["out_tick"],
               sid+" 锁定机位没有覆盖完整分镜。")
        return dict(move="locked", keys=keys, label="原机位锁定",
                    aim=TUNING.get(kind,{}).get("aim",47),
                    fov=[keys[0]["fov"],keys[-1]["fov"]])
    ensure(not set(spec)-set(RANGES)-set(SINGLE)-{"move", "side", "ease", "match_tick"}, sid+" 未知机位字段。")
    name = spec["move"] if "move" in spec else DEFAULTS.get(kind)
    ensure(name in MOVES, sid+" 未知运镜方式。")
    cfg = deepcopy(MOVES[name])
    if name == DEFAULTS.get(kind):
        cfg.update(deepcopy(TUNING.get(kind, {})))
    cfg.update(move=name, sway=0, aim_follow=.5 if kind=="runner" else 1)
    cfg.update(deepcopy(spec))
    ensure(cfg["side"] in ("left", "right", "auto") and cfg["ease"] in ("linear", "smooth", "soft"),
           sid+" 侧向或缓动模式无效。")
    for field, (lo, hi) in {**RANGES, **SINGLE}.items():
        values = cfg[field] if field in RANGES else [cfg[field]]
        ensure(isinstance(values, list) and len(values) == (2 if field in RANGES else 1)
               and all(type(x) in (int, float) and lo <= x <= hi for x in values), sid+" 参数越界 "+field)
    start, end = cfg["distance"]
    if name in ("spiral", "push", "match"):
        ensure(end < start, sid+" 推进镜头距离必须减小。")
    if name == "pull":
        ensure(end > start, sid+" 拉远镜头距离必须增加。")
    if name in ("spiral", "orbit"):
        ensure(cfg["angle"][0] != cfg["angle"][1], sid+" 环绕需要角度变化。")
    if name in ("two_shot", "low"):
        ensure(max(cfg["height"]) <= 36, sid+" 低机位高度超出约定范围。")
    if name == "two_shot":
        ensure(s.get("point") and len(s["point"]) == 3, sid+" 缺少可核验的道具作用点。")
    if name == "whip":
        ensure(s.get("focus"), sid+" 甩镜没有第二个目标。")
    if name == "match":
        t = cfg.get("match_tick")
        ensure(type(t) is int and s["in_tick"]+8 <= t <= s["out_tick"], sid+" 需要有效的回切 Tick。")
    else:
        ensure("match_tick" not in spec, sid+" 回切 Tick 仅限接第一人称。")
    return cfg


def variants(cfg, spec, allow):
    # A supplied endpoint pair is exact. No implicit adjustment of a locked axis.
    sides = ("left", "right") if cfg["side"] == "auto" else (cfg["side"],)
    for side in sides:
        baseline = dict(cfg, side=side)
        yield baseline
        for field, offset in (("distance", -22), ("distance", 26), ("height", 9),
                              ("height", -8), ("fov", 10)):
            if field in spec or field not in allow:
                continue
            lo, hi = RANGES[field]
            values = [x+offset for x in cfg[field]]
            if field == "height" and cfg["move"] in ("two_shot", "low"):
                hi = 36
            if min(values) >= lo and max(values) <= hi:
                yield dict(baseline, **{field: values})


def ease(x, name="smooth"):
    x = min(1, max(0, x))
    if name == "soft":
        return x*x*x*(10+x*(6*x-15))
    return x*x*(3-2*x) if name == "smooth" else x


def filtered(rows, t):
    # Symmetric in time. Clamp beyond death instead of following a spectator or corpse.
    taps = [d.sample(rows, t+i) for i in (-8, -4, 0, 4, 8)]
    return [sum(x[j]*w for (x, _), w in zip(taps, (1, 4, 6, 4, 1)))/16
            for j in range(3)], taps[2][1]


def blend_axis(eye, near, far, weight):
    # Interpolate unit sight directions so a distant player cannot drown out the grenade.
    guide = d.mix(eye, far, math.dist(eye, near)/max(.01, math.dist(eye, far)))
    return d.mix(near, guide, weight)


def trajectory(s, rows, cfg):
    a, b = s["in_tick"], s["out_tick"]
    ensure(b > a, s["id"]+" 机位区间过短。")
    mode, point = cfg["move"], s.get("point")
    sign = 1 if cfg["side"] == "left" else -1
    mid = (a+b)/2
    pivot = d.sample(rows, mid)[0]
    other = d.track(s, s.get("focus"))
    yaw = min(rows, key=lambda r: abs(r["tick"]-s["event_tick"])).get("yaw") or 0
    first, last = rows[0], rows[-1]
    end_move = cfg.get("match_tick", b)
    axis = yaw
    if mode in ("low", "follow", "truck") and s["kind"] != "switch":
        if math.dist(first["xyz"][:2], last["xyz"][:2]) > 30:
            axis = d.bearing(first["xyz"], last["xyz"])
    if mode in ("shoulder", "whip") and other:
        axis = d.bearing(pivot, d.sample(other, mid)[0])
    if mode == "two_shot":
        axis = d.bearing(pivot, point)
    if mode == "whip":
        ensure(other, s["id"]+" 甩镜目标缺少轨迹。")
    if mode == "match":
        ensure(len(rows)>=2 and first["tick"] <= end_move <= last["tick"], s["id"]+" 回切时没有有效视角。")
        left, right, frac = d.segment(rows, end_move)
        ensure(all(p.get(k) is not None for p in (left,right) for k in ("yaw","pitch")), s["id"]+" 缺少视角方向。")
        axis = left["yaw"]+frac*d.angle(right["yaw"], left["yaw"])
        pitch = left["pitch"]+frac*(right["pitch"]-left["pitch"])
    # Preserve event ticks, and sample densely enough for the recorder's linear interpolation.
    n = min(253, b-a, max(12, math.ceil((b-a)/(2 if mode=="whip" or cfg["sway"] else 4))))
    times = sorted({s["event_tick"], end_move, *(a+round((b-a)*i/n) for i in range(n+1))})
    keys = []
    for t in times:
        u = min(1, (t-a)/(end_move-a))
        k = ease(u, cfg["ease"])
        def value(field):
            x, y = cfg[field]
            return x+(y-x)*k
        pos, duck = filtered(rows, t)
        aim = d.move(d.mix(pivot,pos,cfg["aim_follow"]), yaw, 0, cfg["aim"]-min(cfg["aim"]*.38, 16)*duck)
        anchor = d.mix(pivot, pos, cfg["follow"])
        h = value("height")
        if mode == "two_shot":
            anchor = point
        elif mode not in ("low", "follow", "truck"):
            h -= min(16, h*.32)*duck
        lateral = sign*(k-.5)*cfg["slide"]
        eye = d.move(anchor, axis+sign*value("angle"), value("distance"), h, lateral)
        if mode == "two_shot":
            aim = blend_axis(eye, point, aim, .45+.17*k)
        elif mode in ("shoulder", "whip") and other:
            second, crouch = filtered(other, t)
            far = d.move(second, 0, 0, 46-16*crouch)
            ratio = ease((u-.48)/.24, "soft") if mode == "whip" else .45+.32*k
            aim = blend_axis(eye, aim, far, ratio)
        elif mode == "match":
            sight = d.move(eye, axis, 180, -180*math.tan(math.radians(pitch)))
            aim = blend_axis(eye, aim, sight, ease((u-.42)/.58))
        # Small deterministic roll only. Never distort the source POV or the in-game aim.
        sway = cfg["sway"]*math.sin(math.pi*u)*math.sin(2*math.pi*(t-a)/24)
        keys.append(d.key(t, eye, aim, value("fov"), value("roll")+sway))
    return keys

def frame_error(eye, aim, point, fov, roll):
    """Normalized distance from center to estimated 16:9 frame edges, with camera roll."""
    yaw = math.radians(d.bearing(eye, aim))
    pitch = math.atan2(aim[2]-eye[2], math.dist(eye[:2], aim[:2]))
    x, y, z = [p-q for p, q in zip(point, eye)]
    ahead = x*math.cos(yaw)+y*math.sin(yaw)
    side = x*math.sin(yaw)-y*math.cos(yaw)
    up = z*math.cos(pitch)-ahead*math.sin(pitch)
    depth = ahead*math.cos(pitch)+z*math.sin(pitch)
    if depth <= .01:
        return 999.
    r = math.radians(roll)
    w = depth*math.tan(math.radians(fov/2))
    return max(abs(side*math.cos(r)-up*math.sin(r))/w, abs(side*math.sin(r)+up*math.cos(r))*16/(9*w))


def inspect(s, keys, rows, cfg):
    worst, peak, previous, event = 0, 0, None, 0
    a, b = s["in_tick"], s["out_tick"]
    for t in range(a, b+1):
        eye, aim, fov = d.pose(keys, t)
        ka, kb, v = d.segment(keys, t)
        roll = ka["roll"]+(kb["roll"]-ka["roll"])*v
        size = math.dist(eye, aim)
        ensure(size > 1, s["id"]+" 视线距离异常。")
        direction = [(x-y)/size for x, y in zip(aim, eye)]
        if previous is not None:
            peak = max(peak, math.degrees(2*math.asin(min(1, math.dist(previous,direction)/2)))*64)
        previous = direction
        pos, duck = d.sample(rows, t)
        body = d.move(pos, 0, 0, cfg["aim"]-min(cfg["aim"]*.38, 16)*duck)
        points = [body]
        if cfg["move"] == "two_shot" or (s["kind"]=="flash_low" and s.get("point")):
            points.append(s["point"])
        error = max(frame_error(eye, aim, p, fov, roll) for p in points)
        worst = max(worst, error)
        if t == s["event_tick"]:
            event = error
    return dict(max_edge=round(worst, 4), event_edge=round(event, 4), peak_turn=round(peak, 2),
                sampled_ticks=b-a+1, track_end=rows[-1]["tick"])


def rank(s, decision, floor, digest):
    rows = d.track(s, s["target"])
    ensure(rows and all(x["tick"] < y["tick"] for x,y in zip(rows, rows[1:])),
           s["id"]+" 主体轨迹缺失或无序。")
    spec = decision.get("camera", {})
    cfg = settings(s, spec or {"move":DEFAULTS.get(s["kind"])}, digest)
    choices = []
    locked = cfg["move"] == "locked"
    for p in ([cfg] if locked else variants(cfg, spec, decision["allow"])):
        keys = p["keys"] if locked else trajectory(s, rows, p)
        metrics, targets = d.grade(s, keys, rows, floor)
        audit = inspect(s, keys, rows, p)
        metrics.update(audit)
        score = metrics["cost"]+max(0, audit["max_edge"]-.84)*45+max(0, audit["event_edge"]-.9)*180
        # Break close ties in favor of the nominal geometry.
        score += sum(p.get(k) != cfg.get(k) for k in ("height","distance","fov"))*.5
        name = cfg["label"] if locked else cfg["label"]+" · "+("左" if p["side"]=="left" else "右")
        choices.append(dict(name=name, keys=keys, metrics=metrics, targets=targets,
                            score=round(score,3), params={k:v for k,v in p.items() if k!="keys"}))
    choices.sort(key=lambda c:c["score"])
    best = choices[0]
    m = best["metrics"]
    warnings = []
    if not floor:
        warnings.append("无导航数据")
    if (m["unsupported"] or 0) > .1:
        warnings.append("机位可能越界")
    if (m["gaps"] or 0) > .12:
        warnings.append("视线可能受阻")
    if m["event_edge"] >= 1:
        warnings.append("事件时目标可能出画")
    elif m["max_edge"] >= .93 or m["close"] or m["off_center"] > .1:
        warnings.append("构图需复核")
    if m["peak_turn"] > 150:
        warnings.append("转向偏快")
    if rows[0]["tick"] > s["in_tick"] or rows[-1]["tick"] < s["out_tick"]:
        warnings.append("轨迹外沿用最近有效位置")
    return dict(options=len(choices), selected=best, warnings=warnings, original=None,
                backups=[{k:v for k,v in c.items() if k!="targets"} for c in choices[1:3]])
