import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import archive


class Archive(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.source = self.folder/"upload.mp4"
        self.dest = self.folder/"collection.mp4"
        self.source.write_bytes(b"keep this source")

    def test_constant_grid_allows_reordering_only(self):
        archive.check_grid([0, 256, 128], "1/15360", 3)
        for pts in ([0, 128], [0, 128, 128], [128, 256, 384], [0, 127, 256]):
            with self.assertRaises(ValueError):
                archive.check_grid(pts, "1/15360", 3)

    def test_invalid_inputs(self):
        v = dict(codec_type="video", width=3840, height=2160, avg_frame_rate="120/1",
                 r_frame_rate="120/1", nb_frames="120", duration_ts=15360, time_base="1/15360",
                 start_pts=0, color_range="tv", color_primaries="bt709", color_transfer="bt709",
                 color_space="bt709", pix_fmt="yuv420p10le")
        a = dict(codec_type="audio", codec_name="aac", sample_rate="48000", channels=2,
                 time_base="1/48000", start_pts=0, duration_ts=48000)
        archive.check_streams([v, a], archive.UHD)
        for tracks in ([v], [v, a, a], [dict(v, avg_frame_rate="60/1"), a],
                       [dict(v, color_transfer="smpte2084"), a], [dict(v, width=1920), a],
                       [v, dict(a, duration_ts=47000)], [v, dict(a, start_pts=480)]):
            with self.assertRaises(ValueError):
                archive.check_streams(tracks, archive.UHD)

    def test_no_overwrite_or_path_escape(self):
        self.dest.write_bytes(b"private")
        for dest in (self.source, self.dest, self.folder/".."/"other.mp4", self.folder/"file.txt"):
            with self.assertRaises(ValueError):
                archive.convert(self.folder, self.source, dest)
        self.assertEqual(self.dest.read_bytes(), b"private")
        self.assertEqual(self.source.read_bytes(), b"keep this source")
        os.link(self.source, self.folder/"alias.mp4")
        with self.assertRaises(ValueError):
            archive.stamp(self.source)

    def test_mismatch_never_publishes(self):
        original = dict(pixel_format="yuv420p", frames=41, audio_samples=16400,
                        audio_sha256="abc", pcm_sha256="xyz", sha256=archive.digest(self.source))
        for key in ("frames", "pixel_format", "audio_samples", "audio_sha256", "pcm_sha256"):
            wrong = {**original, key: "mismatch"}
            with patch.object(archive, "inspect", side_effect=[original, wrong]), patch.object(sp, "run"):
                with self.assertRaisesRegex(ValueError, "不一致"):
                    archive.convert(self.folder, self.source, self.dest)
            self.assertEqual(list(self.folder.iterdir()), [self.source])

    def test_notes_are_bound_to_one_movie(self):
        master = dict(file="final.mp4", bytes=777, sha256="f"*64, frames=120)
        for name in ("拍摄与剪辑手册.md", "技术手法.md"):
            (self.folder/name).write_text("已复核", encoding="utf-8")
        data = dict(master=master, fps=120, edit=[{"start": 0, "end": 120}])
        (self.folder/"镜头参数.json").write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(len(archive.check_notes(self.folder, master)), 3)
        for key in master:
            with self.assertRaises(ValueError):
                archive.check_notes(self.folder, {**master, key: "different"})
        (self.folder/"技术手法.md").write_bytes(b"  ")
        with self.assertRaises(ValueError):
            archive.check_notes(self.folder, master)

    @unittest.skipUnless(os.environ.get("CS2_CINEMATIC_TEST_MEDIA"), "set the FFmpeg bin path for encoding tests")
    def test_round_trip_4k(self):
        media = Path(os.environ["CS2_CINEMATIC_TEST_MEDIA"])
        for fmt in ("yuv420p", "yuv420p10le"):
            src, dst = self.folder/(fmt+"-4k.mp4"), self.folder/(fmt+"-hd.mp4")
            # 41 frames leave an AAC tail of 16 samples. A millisecond movie timescale can truncate it.
            sp.run([media/"ffmpeg.exe", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i",
                    "testsrc2=size=3840x2160:rate=120,trim=end_frame=41,setsar=1,format="+fmt+
                    ",setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
                    "-f", "lavfi", "-i", "sine=sample_rate=48000,atrim=end_sample=16400",
                    "-c:v", "libx264", "-threads", "4", "-preset", "ultrafast", "-colorspace", "bt709",
                    "-color_range", "tv", "-color_trc", "bt709", "-color_primaries", "bt709",
                    "-c:a", "aac", "-ac", "2", "-movie_timescale", "48000", src], check=True, timeout=120)
            before = archive.digest(src)
            report = archive.convert(media, src, dst)
            self.assertEqual(report["frames"], 41)
            self.assertEqual(report["audio_samples"], 16400)
            self.assertEqual(report["pixel_format"], fmt)
            self.assertEqual(archive.digest(src), before)
            self.assertEqual(archive.inspect(media, dst, archive.HD), report)


if __name__ == "__main__":
    unittest.main()
