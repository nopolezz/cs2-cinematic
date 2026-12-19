"""Plan speed and camera progress over continuous actions, independently of cut count."""
from __future__ import annotations

from bisect import bisect_right
from itertools import pairwise

from cutlist import RATE, require

FAMILIES = {"pov":"combat", "runner":"combat", "shoulder":"combat",
            "rotate":"travel", "approach":"travel", "objective":"objective",
            "identity":"identity", "clutch":"clutch", "finish":"finish"}


def family(c):
    return FAMILIES.get(c["kind"])


def related(a, b):
    gap = b["lo"] - a["hi"]
    if not family(a) or family(a) != family(b) or gap < -.55:
        return False
    if family(a) == "combat":
        return gap <= 1.0
    return gap <= 1.5*RATE and (a["shot"] == b["shot"] or a["kind"] == b["kind"])


def sections(clips):
    blocks = []
    for c in clips:
        if not blocks or not related(blocks[-1][-1], c):
            blocks.append([])
        blocks[-1].append(c)
    return blocks


def reflow(clips, rhythm):
    """First fix source selections. Only then allocate output frames and effect clocks."""
    cursor = 0
    owners = {}
    for number, block in enumerate(sections(clips), 1):
        length = sum(c["count"]/c["fps"] for c in block)
        offset = 0.
        beginning = cursor
        for i,c in enumerate(block):
            incoming = block[i-1]["kind"] if i else None
            ctx = (offset, length, len(block), incoming)
            edges, detail = rhythm.curve(c,c["first"],c["count"],c["lo"],c["kind"],c["hits"],ctx)
            n = len(edges)-1
            moments = {}
            for key in c["moments"]:
                frame = (int(key)-c["lo"])*c["fps"]/RATE
                require(0 <= frame < c["count"], "关键事件超出镜头边界。")
                moments[key] = min(n-1,bisect_right(edges, frame)-1)
            for tick in c["hits"]:
                owners[tick] = cursor+moments[str(tick)]
            c.update(a=cursor, b=cursor+n, n=n, edges=edges, moments=moments, rhythm=detail)
            cursor += n
            offset += c["count"]/c["fps"]
        for c in block:
            c["sequence"] = dict(id=number, role=family(c) or c["kind"], count=len(block),
                                 offset=c["a"]-beginning, frames=cursor-beginning)
    return cursor, owners


def review(clips):
    result = []
    for i, (a,b) in enumerate(pairwise(clips)):
        linked = a["sequence"]["id"] == b["sequence"]["id"]
        delta = b["lo"]-a["hi"]
        end = (a["edges"][-1]-a["edges"][-2])*120/a["fps"]
        start = b["edges"][1]*120/b["fps"]
        result.append(dict(index=i+1, frame=b["a"], linked=linked,
                           source_gap_ticks=round(delta,3), rewind=delta < -1,
                           exit=round(end,4), entry=round(start,4)))
    return result
