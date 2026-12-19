"""Offline regression tests. No Steam, game, configuration, or real recordings."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
try:
    import numpy as np
except ImportError:
    np = None
if np is not None:
    import rhythm
    import native_audio as audio
    import edit


@unittest.skipIf(np is None, "Use the local parser environment with NumPy")
class TestRhythm(unittest.TestCase):
    def test_wrap_and_transfer(self):
        self.assertAlmostEqual(rhythm.turn(179, -179), 2)
        self.assertAlmostEqual(rhythm.turn(-179, 179), -2)
        rows = {k: SimpleNamespace(X=0, Y=0, pitch=0, yaw=v, active_weapon_name="AK", is_alive=True)
                for k, v in enumerate([0, 0, 8, 29, 29, 29, 29, 29, 29, 29, 29, 29])}
        data = rhythm.classify(rows, [1,7], [], [])
        self.assertEqual(data[2][0], "transfer")
        self.assertEqual(data[6][0], "spray")
        self.assertEqual(data[11][0], "hold")

    def test_attack_locked_and_empty_run_compressed(self):
        for rate in (240,480):
            r = object.__new__(rhythm.Rhythm)
            r.actions = {i: ("run", 10, 200) for i in range(210)}
            r.locks = [(t,"fire",7,13) for t in (65,71,77,83)]
            r.media = None
            r.last = 300
            with patch("rhythm.motion", return_value=np.zeros(rate*3)):
                edges, stats = r.curve(dict(fps=rate),0,rate*3,0,"pov",[77])
            speed = np.diff(edges)*120/rate
            self.assertGreater(stats["high"], 1.45)
            self.assertTrue(np.allclose(speed[(np.array(edges[:-1])>=rate)&
                                               (np.array(edges[:-1])<1.35*rate)], 1))
            self.assertEqual(len(stats["events"]),4)
            self.assertEqual(edges[-1],rate*3)
            self.assertTrue(np.all(np.diff(edges)>=1))
            with patch("rhythm.motion", return_value=np.full(rate*3,60.)):
                fast, stats = r.curve(dict(fps=rate),0,rate*3,0,"pov",[77])
            self.assertEqual(len(fast),361)

    def test_whole_burst_and_silence_have_exact_length(self):
        for count in (33,67,777,1203):
            edges = rhythm.invert(np.ones(count),480,np.ones(count,bool))
            self.assertGreaterEqual(min(np.diff(edges)),1)
            x = np.zeros((count*100,2),dtype=np.float32)
            x[count*50] = 1
            y, log = audio.natural(x,edges*100,[[0,len(x)]],[("fire",42,count*50)])
            self.assertEqual(len(y),400*(len(edges)-1))
            self.assertTrue(np.isfinite(y).all())
            self.assertEqual(y[:,0].sum(),1)
            self.assertEqual(np.argmax(y[:,0]),log["events"][0]["sound_sample"])

    def test_native_samples_unchanged_under_fire(self):
        # Skip 100 ms in the quiet middle, preserve each 1x island sample for sample.
        x = np.random.default_rng(7).normal(size=(48000,2)).astype(np.float32)
        edges = np.r_[0,np.cumsum([400]*42+[600]*24+[400]*42)]
        y, log = audio.natural(x,edges,[[1000,16000],[32000,47000]],
                               [("fire",100,6000),("fire",132,36400)])
        np.testing.assert_array_equal(y[1000:16000],x[1000:16000])
        np.testing.assert_array_equal(y[27200:42200],x[32000:47000])
        self.assertTrue(all(e["error_ms"]==0 for e in log["events"]))

    def test_slow_tail_no_retrigger(self):
        x = np.zeros((48000,2),np.float32)
        x[12000:12004]=1
        x[36200]=.5
        y,_=audio.natural(x,np.r_[0,np.cumsum([400]*60+[300]*80)],[[9000,20500]],
                          [("fire",1,12000)])
        np.testing.assert_array_equal(x[:20000],y[:20000])
        self.assertLessEqual(y[:,0].sum(),4.5)

    def test_duplicate_owner_and_crosscut(self):
        c=dict(lo=50,hi=100,first=0,count=120,fps=240,path="same",hits=[],kind="runner")
        d=dict(c,kind="pov",hits=[81],first=120)
        self.assertEqual(len(audio.contiguous([c,d])),1)
        chunks = [np.ones((18000,2),np.float32) for _ in range(2)]
        logs = [dict(events=[dict(kind="fire",tick=81,sound_sample=7000)]) for _ in range(2)]
        audio.duck_replays([[c],[d]],chunks,logs)
        self.assertLess(chunks[0][7000,0],.03)
        self.assertTrue(np.all(chunks[1]==1))
        self.assertTrue(logs[1]["events"][0]["primary"])

    def test_prefer_continuous_runner_over_earlier_replay(self):
        groups=[[dict(lo=a,hi=b,kind=k,hits=[])] for a,b,k in
                ((115,140,"blinded"),(70,108,"pov"),(108,168,"runner"),(168,215,"pov"))]
        logs=[dict(events=[dict(kind="fire",tick=120,sound_sample=5000)] if i in (0,2) else [])
              for i in range(4)]
        chunks=[np.ones((15000,2),np.float32) for _ in range(4)]
        audio.duck_replays(groups,chunks,logs)
        self.assertFalse(logs[0]["events"][0]["primary"])
        self.assertTrue(logs[2]["events"][0]["primary"])
        self.assertTrue(np.all(chunks[2] == 1))

    def test_plan_identity_before_opening(self):
        with patch("rhythm.fingerprint",return_value="wrong"):
            with self.assertRaisesRegex(ValueError,"不一致"):
                rhythm.analyze({"sha256":"right"},Path("other.dem"))
