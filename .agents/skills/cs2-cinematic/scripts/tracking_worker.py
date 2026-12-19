"""Isolated OpenCV worker. Input comes only from the fresh projection run."""
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import setup_env as setup
import tracking
import cv2 as cv
import numpy as np


def video_path(local, source):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", source):
        raise ValueError("原片标识无效。")
    folder = local
    for name in ("takes", source, "raw", "take0000", "video.mp4"):
        folder = setup.checked(folder/name)
    if not folder.is_file():
        raise ValueError("缺少已核实的第三人称原片。")
    return folder


def decode(path, s, *, inspect=None):
    video = cv.VideoCapture(str(path), cv.CAP_FFMPEG)
    try:
        if (not video.isOpened() or (video.get(cv.CAP_PROP_FRAME_WIDTH),
                video.get(cv.CAP_PROP_FRAME_HEIGHT)) != tracking.SIZE
                or abs(video.get(cv.CAP_PROP_FPS)-s["fps"]) > .02
                or video.get(cv.CAP_PROP_FRAME_COUNT) < s["first"]+s["count"]):
            raise ValueError("原片无法打开，或尺寸、帧率、帧数与投影不符。")
        cursor = -1

        def image(index):
            nonlocal cursor
            if not cursor < index < s["first"]+s["count"]:
                raise ValueError("追踪原片采样越界。")
            while cursor < index:
                if not video.grab():
                    raise ValueError("原片提前结束。")
                cursor += 1
            ok, frame = video.retrieve()
            if not ok or frame.shape[:2] != tracking.SIZE[::-1]:
                raise ValueError("解码失败或尺寸变化。")
            return frame if inspect else cv.cvtColor(frame, cv.COLOR_BGR2GRAY)
        return inspect(image) if inspect else tracking.track(s, image)
    finally:
        video.release()


def process(local, r):
    if (r["schema"]!="cs2-projection/1" or tuple(r["resolution"])!=tracking.SIZE
            or r["fps"]!=120 or r["tick_rate"]!=64):
        raise ValueError("不支持的投影版本或采样时钟。")
    cv.setNumThreads(3)
    cv.setRNGSeed(0)
    parts = []
    for s in r["segments"]:
        note = {k:s[k] for k in ("index","source","shot","kind","target","first","count","fps","mode","a","b")}
        if s["mode"] == "recorded":
            if s["kind"]=="pov" or s["count"]!=len(s["raw_projection"]):
                raise ValueError("录制证据或投影长度不符。")
            note.update(keys_digest=s["keys_digest"], **decode(video_path(local, s["source"]), s))
            note["output"] = [[f["frame"], f["raw"]] for f in s["frames"]]
        parts.append(note)
    return dict(schema="cs2-tracking/1", storyboard=r["storyboard"], round=r["round"],
                opencv=cv.__version__, numpy=np.__version__, resolution=r["resolution"],
                fps=r["fps"], segments=parts)


def inspect_regions(local, projection, report, profiles):
    import occlusion
    parts = []
    for s,t,p in zip(projection["segments"], report["segments"], profiles, strict=True):
        part = {k:t[k] for k in ("index","shot","source","target","kind","first","fps","count","mode")}
        part["policy"] = p
        if s["mode"] == "recorded":
            part["keys_digest"] = s["keys_digest"]
            path = video_path(local, s["source"])
            part.update(decode(path,s,inspect=lambda image:occlusion.analyze(s,t,p,image)))
        parts.append(part)
    return dict(schema="cs2-occlusion-evidence/1", storyboard=report["storyboard"],
                round=report["round"], resolution=report["resolution"], segments=parts)


if __name__ == "__main__":
    local = setup.owned(setup.ROOT)
    projection = json.load(sys.stdin)
    profiles = projection.pop("subject_policies", None)
    report = process(local, projection)
    if profiles is not None:
        report["occlusion"] = inspect_regions(local, projection, report, profiles)
    json.dump(report, sys.stdout, ensure_ascii=False, allow_nan=False, separators=(",",":"))
