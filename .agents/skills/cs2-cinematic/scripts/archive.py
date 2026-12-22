"""Verify a collection copy, or prepare one from a 4K upload. Never delete project files."""
from __future__ import annotations

import argparse
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probes
import setup_env as setup
from cutlist import require

HD = (1920, 1080)
UHD = (3840, 2160)


def plain(path):
    require(".." not in path.parts, "请使用不含上级跳转的本地路径。")
    path = path.absolute()
    require(not str(path).startswith("//") and not str(path).startswith(chr(92)*2)
            and not any(":" in p for p in path.parts[1:]), "请使用本机普通文件。")
    for parent in reversed(path.parents):
        setup.checked(parent)
    return setup.checked(path)


def stamp(path):
    st = plain(path).lstat()
    require(path.is_file() and st.st_nlink == 1 and st.st_size > 0, "需要非空、无硬链接的普通文件。")
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def check_streams(streams, size):
    tracks = {s["codec_type"]: s for s in streams}
    require(len(streams) == 2 and set(tracks) == {"video", "audio"}, "需要单画面和单音轨。")
    v, a = tracks["video"], tracks["audio"]
    n = int(v["nb_frames"])
    require((v["width"], v["height"]) == size and n > 0 and
            Fraction(v["avg_frame_rate"]) == Fraction(v["r_frame_rate"]) == 120 and
            v["start_pts"] == 0 and v["duration_ts"] * Fraction(v["time_base"]) == Fraction(n, 120),
            "请核实成片分辨率、帧率和全片时长，不补帧。")
    require(a["codec_name"] == "aac" and a["sample_rate"] == "48000" and a["channels"] == 2
            and Fraction(a["time_base"]) == Fraction(1, 48000) and a["start_pts"] == 0
            and abs(a["duration_ts"] - n*400) <= 400, "需要与画面对齐的 48 kHz 双声道 AAC。")
    if size == UHD:
        require(v.get("pix_fmt") in ("yuv420p", "yuv420p10le") and v.get("color_range") == "tv"
                and all(v.get(k) == "bt709" for k in ("color_space", "color_transfer", "color_primaries"))
                and v.get("sample_aspect_ratio", "1:1") == "1:1"
                and not any(s.get("rotation") for s in v.get("side_data_list", [])),
                "自动缩小仅支持方形像素、无旋转、明确标记的 BT.709 限幅 SDR。")
    return v, a


def check_grid(pts, time_base, n):
    step = 1 / (120 * Fraction(time_base))
    require(step.denominator == 1 and len(pts) == n
            and all(p == i*step.numerator for i, p in enumerate(sorted(pts))),
            "视频帧时间戳不连续。")


def inspect(media, path, size):
    before = stamp(path)
    def probe(*args):
        return sp.check_output([media/"ffprobe.exe", "-v", "error", *args, path], timeout=300)
    streams = json.loads(probe("-show_streams", "-of", "json"))["streams"]
    v, a = check_streams(streams, size)
    n = int(v["nb_frames"])
    pts = probe("-select_streams", "v:0", "-show_entries", "packet=pts", "-of", "csv=p=0")
    check_grid([int(t) for t in pts.splitlines() if t], v["time_base"], n)
    packets = probe("-select_streams", "a:0", "-show_entries", "packet=pts,duration,data_hash",
                    "-show_data_hash", "sha256", "-of", "compact")
    require(b"SHA256:" in packets, "缺少音频包。")
    # Count decoded frames, and hash the decoded audio as well as the packet payloads and times.
    result = sp.run([media/"ffmpeg.exe", "-v", "error", "-nostdin", "-xerror", "-progress", "pipe:2",
                     "-i", path, "-map", "0:v:0", "-fps_mode", "passthrough", "-f", "null", "-",
                     "-map", "0:a:0", "-c:a", "pcm_f32le", "-f", "hash", "-hash", "sha256", "-"],
                    capture_output=True, timeout=7200, check=True)
    counts = [int(s[6:]) for s in result.stderr.splitlines() if s.startswith(b"frame=")]
    require(counts and counts[-1] == n and b"progress=end" in result.stderr
            and result.stdout.startswith(b"SHA256="), "全片解码不完整。")
    master = dict(file=path.name, bytes=before[2], sha256=digest(path), frames=n,
                  resolution=list(size), fps=120, codec=v["codec_name"], pixel_format=v["pix_fmt"],
                  audio_samples=a["duration_ts"], audio_sha256=hashlib.sha256(packets).hexdigest(),
                  pcm_sha256=result.stdout.strip().split(b"=")[1].decode("ascii"))
    require(stamp(path) == before, "验收期间文件发生变化。")
    return master


def convert(media, source, dest):
    """Publish a new file only after verification. Never replace an existing pathname."""
    dest = plain(dest)
    require(dest.suffix.lower() == ".mp4" and dest.parent.is_dir() and not os.path.lexists(dest),
            "请指定已有目录中的新 MP4 文件名，不能覆盖文件。")
    before = stamp(source)
    original = inspect(media, source, UHD)
    ten = original["pixel_format"] == "yuv420p10le"
    codec = (["-c:v", "libx265", "-tag:v", "hvc1", "-x265-params", "log-level=error"]
             if ten else ["-c:v", "libx264", "-threads", "6"])
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".archive-") as td:
        tmp = Path(td)/"collection.mp4"
        sp.run([media/"ffmpeg.exe", "-nostdin", "-v", "error", "-xerror", "-n", "-i", source,
                "-map", "0:v:0", "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
                "-vf", "scale=1920:1080:flags=lanczos+accurate_rnd,setsar=1", "-fps_mode", "passthrough",
                *codec, "-preset", "fast", "-crf", "14", "-pix_fmt", original["pixel_format"],
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                "-c:a", "copy", "-video_track_timescale", "15360", "-movie_timescale", "48000",
                "-movflags", "+faststart", tmp], check=True, timeout=14400)
        master = inspect(media, tmp, HD)
        require(all(master[k] == original[k] for k in
                    ("frames", "pixel_format", "audio_samples", "audio_sha256", "pcm_sha256")),
                "缩小后帧数、位深或原音轨不一致。")
        require(stamp(source) == before and digest(source) == original["sha256"] and stamp(source) == before,
                "投稿文件已变化。")
        plain(dest)
        if os.name == "nt":
            tmp.rename(dest)  # Windows rename refuses an existing destination.
        else:
            os.link(tmp, dest)
    require(digest(dest) == master["sha256"], "收藏版写入后校验不符。")
    return dict(master, file=dest.name)


def check_notes(folder, master):
    files = {}
    for name in ("拍摄与剪辑手册.md", "技术手法.md", "镜头参数.json"):
        path = folder/name
        before = stamp(path)
        data = path.read_bytes()
        text = data.decode("utf-8-sig")
        require(text.strip() and stamp(path) == before, "风格笔记为空或已变化。")
        files[name] = hashlib.sha256(data).hexdigest()
        if name.endswith(".json"):
            note = json.loads(text)
            saved = note["master"]
            require(note["fps"] == 120 and note["edit"]
                    and all(saved[k] == master[k] for k in ("file", "bytes", "sha256"))
                    and saved.get("frames", master["frames"]) == master["frames"],
                    "镜头参数未关联这份收藏版或没有剪辑记录。")
    return files


def indexed(folder, master, hashes, store=None):
    import technique_library as library
    index = library.load(store)
    db = library.folder(store).parent/"成片经验"
    row = index["films"].get(folder.name)
    require(folder.resolve()==(db/folder.name).resolve() and row and row["master"]==master["sha256"]
            and row["hashes"]==hashes and row["edits"] and row["edits"][-1]["frames"][1]==master["frames"]
            and any([folder.name,i] in index["cases"].get(k,[])
                    for i,c in enumerate(row["cases"]) for k in c["tags"]),
            "本片风格笔记尚未进入可检索索引，请先完成经验对照并重建索引，暂缓清理。")
    return dict(digest=index["digest"], shots=len(row["edits"]), cases=len(row["cases"]))


def main():
    parser = argparse.ArgumentParser(description="只验收 1080p120 收藏版，或从 4K120 新建一份。不会清理工程。")
    parser.add_argument("movie", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--output", type=Path, help="仅用于 4K120 投稿版，指定新的 1080p120 文件")
    group.add_argument("--notes", type=Path, help="核对本期三份私人风格文件和收藏版的关联")
    parser.add_argument("--store", type=Path, help="指定个人风格库")
    args = parser.parse_args()
    try:
        source = plain(args.movie)
        require(source.suffix.lower() == ".mp4", "请选择本地 MP4 成片。")
        local = setup.owned(setup.ROOT)
        require(not setup.checked(setup.checked(local/"guard")/"pending.json").exists(),
                "存在待恢复的录制会话。")
        media, _, reason = probes.media(setup.settings(local), setup.ROOT)
        require(media, reason)
        master = convert(media, source, args.output) if args.output else inspect(media, source, HD)
        report = {"master": master}
        if args.notes:
            report["notes"] = check_notes(plain(args.notes), master)
            report["index"] = indexed(args.notes, master, report["notes"], args.store)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ZeroDivisionError, sp.SubprocessError) as exc:
        print("归档验收失败，请保留原文件和工程。", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
