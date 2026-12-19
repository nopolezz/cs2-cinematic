"""Offline checks for authored replay sound and slow-motion endings."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
try:
    import numpy as np
except ImportError:
    np = None
if np is not None:
    import native_audio as audio


@unittest.skipIf(np is None, "需要项目中的 NumPy")
class FlightAudioTests(unittest.TestCase):
    def test_replay_keeps_perspective_at_authored_gain_only(self):
        source = dict(shot="P", a=0, b=50, lo=50, hi=100, hits=[80], kind="pov", post={})
        replay = dict(source, shot="R", a=50, b=100, hits=[], kind="reverse",
                      post=dict(gain_db=-12, replay_audio="perspective"))
        ordinary = dict(replay, shot="X", a=100, b=150, post={})
        clips = [source, replay, ordinary]
        chunks = [np.ones((20000, 2), np.float32) for c in clips]
        logs = [dict(shots=[c["shot"]], start_frame=c["a"],
                     events=[dict(kind="fire", tick=80, sound_sample=8000)]) for c in clips]
        audio.duck_replays([[c] for c in clips], chunks, logs)
        self.assertEqual([r["events"][0]["primary"] for r in logs], [True, False, False])
        self.assertEqual(logs[1]["events"][0]["replay_audio"], "perspective")
        self.assertNotIn("replay_audio", logs[2]["events"][0])
        track = np.concatenate(chunks)
        audio.apply_levels(track, clips, logs)
        np.testing.assert_allclose(track[8000], 1.)
        np.testing.assert_allclose(track[28000], 10**(-12/20))
        self.assertLess(track[48000, 0], .03)

    def tail(self):
        # Original sample 12000 is the last shot. The final half-second slows to 0.75x.
        src = np.full((48000, 2), .08, np.float32)
        src[12000] = .9
        src[46900] = .7
        edges = np.r_[0, np.cumsum([4]*60+[3]*80)]
        c = dict(shot="P", kind="pov", a=0, count=480, fps=480, lo=100, first=0,
                 post=dict(tail_audio="natural"), edges=edges,
                 rhythm=dict(events=[("fire",116),("kill",116)], guards=[[9000,21100]]))
        return src, c

    def test_once_at_native_rate_then_monotonic_release(self):
        src, c = self.tail()
        x, log = audio.group_track(src, [c])
        self.assertEqual(len(x), 140*400)
        note = log["tail_audio"]
        self.assertEqual(note["status"], "applied")
        self.assertEqual(note["fire"], 12000)
        np.testing.assert_array_equal(x[:21100], src[:21100])
        self.assertEqual(np.count_nonzero(x[:, 0] > .1), 1)
        self.assertTrue(np.all(np.diff(x[21100:, 0]) <= 0))
        self.assertFalse(x[note["stop"]:].any())
        self.assertFalse(any(j[0] >= note["start"] for j in log["joins"]))

    def test_keep_later_actions_and_nonterminal_clips(self):
        src, c = self.tail()
        old, old_log = audio.group_track(src, [dict(c, post={})])
        tmp, tmp_log = audio.group_track(src, [c], terminal=False)
        np.testing.assert_array_equal(tmp, old)
        self.assertEqual(tmp_log, old_log)
        self.assertNotIn("tail_audio", tmp_log)
        c["rhythm"]["events"].append(("switch", 128))
        c["rhythm"]["guards"].append([20300, 22400])
        src[21000] = .65
        x, log = audio.group_track(src, [c])
        self.assertEqual(log["tail_audio"]["status"], "later_event")
        old, _ = audio.group_track(src, [dict(c, post={})])
        np.testing.assert_array_equal(x, old)
        self.assertEqual(x[21000, 0], src[21000, 0])

    def test_no_fire_no_fabricated_tail(self):
        src, c = self.tail()
        c["rhythm"] = dict(guards=[], events=[])
        old, _ = audio.group_track(src, [dict(c, post={})])
        x, log = audio.group_track(src, [c])
        self.assertEqual(log["tail_audio"]["status"], "no_fire")
        np.testing.assert_array_equal(x, old)


if __name__ == "__main__":
    unittest.main()
