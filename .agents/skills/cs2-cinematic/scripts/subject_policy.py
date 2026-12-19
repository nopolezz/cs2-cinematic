"""Resolve review priorities from an already validated storyboard, without editing it."""
from copy import deepcopy

# intent, protected visual proxies, design allowances, items needing manual inspection
RULES = {
    "identity": ("entry", "head chest", "entry_reveal", ""),
    "approach": ("approach", "chest torso", "entry_reveal leg_crop", ""),
    "runner": ("run", "chest torso", "leg_crop", "movement"),
    "rotate": ("run", "chest torso", "leg_crop", "movement"),
    "reverse": ("opponent", "chest torso", "leg_crop", "movement"),
    "shoulder": ("shoulder", "shoulders focus", "body_crop", "weapon firing_line"),
    "opponent": ("opponent", "head chest", "body_crop", "opponent_view"),
    "ally_fall": ("impact", "head chest", "fall_exit", "impact"),
    "clutch": ("establish", "chest torso", "small_subject", "spatial_relation"),
    "objective": ("objective", "chest shoulders", "body_crop", "hands bomb"),
    "finish": ("finish", "head chest", "body_crop", "ending"),
    "flash_low": ("utility_wide", "chest torso", "small_subject", "grenade spatial_relation"),
    "utility": ("utility", "shoulders chest", "action_cover", "hands grenade"),
    "blinded": ("reaction", "shoulders chest", "action_cover", "hands reaction"),
    "switch": ("switch", "shoulders chest", "action_cover", "hands weapon"),
}
FACE = ("face_closeup", "head", "body_crop", "face_detail")
UNKNOWN = ("unclassified", "head chest", "", "intent")


def policy(shot):
    kind = shot["kind"]
    move = (shot.get("camera") or {}).get("move")
    rule = RULES.get(kind, UNKNOWN)
    source = "kind" if kind in RULES else "fallback"
    framing = shot.get("framing", "")
    # Use affirmative composition cues only. Never infer permissions from player names.
    if kind == "pov":
        rule, source = ("pov", "", "", "pov"), "kind"
    elif (framing.startswith(("面部特写","脸部特写","近景，面部"))
          or (kind=="finish" and "面部特写" in shot["purpose"])):
        rule, source = FACE, "framing"
    elif move == "shoulder" and kind != "ally_fall":
        rule, source = RULES["shoulder"], "camera"
    elif move == "reaction" and kind not in RULES:
        rule, source = ("reaction", "shoulders chest", "", "reaction"), "camera"
    intent, protected, allow, manual = rule
    return dict(intent=intent, derived_from=source, protected=protected.split(),
                allowances=allow.split(), manual=manual.split(),
                review_window="ending" if kind=="finish" else "event" if shot.get("protection") else "whole",
                event_tick=shot["event_tick"], protection=deepcopy(shot.get("protection")),
                camera_move=move, locks=list(shot.get("locks", [])),
                **{k:shot.get(k,"") for k in ("purpose","framing","action","entry","exit")})


def profiles(board, projection):
    if board["digest"] != projection["storyboard"]:
        raise ValueError("主体保护规则与分镜串版。")
    shots = {s["id"]:s for s in board["shots"]}
    result = []
    for part in projection["segments"]:
        shot = shots[part["shot"]]
        if any(shot.get(k)!=part.get(k) for k in ("target","focus","kind","event_tick")):
            raise ValueError("镜头与保护对象不匹配。")
        result.append(policy(shot))
    return result
