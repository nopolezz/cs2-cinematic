"""Offline only. Run CV cases with the isolated tracking-v1 interpreter."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import edit
import tracking_run
try:
    import cv2 as cv
except ModuleNotFoundError:
    cv = None
else:
    import numpy as np
    import tracking as tr
    import tracking_worker as worker


class Routing(unittest.TestCase):
    def test_exclusive(self):
        args = ["plan.json","--storyboard","board.json","--track-subjects"]
        self.assertTrue(edit.parse_args(args).projection)
        self.assertFalse(edit.parse_args(["plan.json","--projection","--storyboard","b"]).track_subjects)
        for other in (["--render"],["--check-sources"],["--legacy-timing"],["--match","t"],["--audit","a"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                edit.parse_args(args+other)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            edit.parse_args(["p","--track-subjects"])

    def test_no_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                tracking_run.interpreter(Path(folder))
            self.assertEqual(list(Path(folder).iterdir()), [])


@unittest.skipUnless(cv is not None,"use tracking-v1 for OpenCV")
class Tracking(unittest.TestCase):
    def setUp(self):
        cv.setNumThreads(2)
        self.center = np.array([240.,135.])

    def test_reject_background(self):
        for kind in ("wall","corner","blank","line","stripes"):
            a = np.full((270,480),200,np.uint8)
            if kind == "wall":
                a[:,:240] = 40
            if kind == "corner":
                a[135:,240:] = 40
            if kind == "line":
                a[:,210:270] = 40
            if kind == "stripes":
                a[:,::4] = 40
            out = tr.Tracker(240,1).step(a,(self.center,29),0)
            self.assertEqual(out["state"],"uncertain",kind)
            self.assertNotIn("head",out)

    def test_translation_and_dropout(self):
        a = np.full((270,480),196,np.uint8)
        cv.ellipse(a,(248,134),(28,32),0,0,360,40,-1)
        for x in range(231,265,7):
            for y in range(120,152,8):
                cv.circle(a,(x,y),2,94,-1)
        t = tr.Tracker(240,1)
        first = t.step(a,(self.center,29),0)
        self.assertEqual(first["state"],"located")
        self.assertLess(np.linalg.norm(np.array(first["head"])-[248,134]),10)
        second = t.step(np.roll(a,5,axis=1),(self.center+[5,0],29),4)
        self.assertEqual(second["state"],"tracked")
        self.assertGreaterEqual(second["inliers"],5)
        self.assertAlmostEqual(second["head"][0]-first["head"][0],5,delta=2)
        self.assertEqual(t.step(np.zeros_like(a),(self.center,29),8)["state"],"uncertain")
        self.assertIsNone(t.last)

    def test_exclusion(self):
        for state in ("not_alive","behind","outside_track","offscreen"):
            self.assertIsNone(tr.prior({"state":state}))
        self.assertIsNone(tr.prior(dict(state="partial",marks=dict(head=[-1,30],chest=[3,72]))))
        self.assertIsNotNone(tr.prior(dict(state="partial",marks=dict(head=[100,30],chest=[100,72]))))

    def test_gaps(self):
        for end in ("uncertain","located","excluded","tracked"):
            rows = [dict(state="located",head=[1,4]),dict(state="unsampled"),dict(state=end,head=[9,6])]
            tr.interpolate(rows,[(np.array([0,0]),10)]*3,240)
            if end == "tracked":
                self.assertEqual(rows[1],dict(state="interpolated",head=[5.,5.]))
            else:
                self.assertNotIn("head",rows[1])

    def test_retract_stationary_seed_before_interpolation(self):
        rows = [dict(state="located",head=[10,20]),dict(state="unsampled"),
                dict(state="tracked",head=[11,20]),dict(state="uncertain",reason="static_patch")]
        hints = [(np.array([10+3*i,20]),12) for i in range(4)]
        tr.reject_static(rows,hints,240)
        tr.interpolate(rows,hints,240)
        self.assertTrue(all("head" not in r for r in rows))
        self.assertEqual(rows[1]["state"],"unsampled")

    def test_exact_indices(self):
        s = dict(first=101,fps=480,frames=[dict(raw=103,frame=12),dict(raw=106,frame=13)],
                 events={"10":13},event_tick=10,origin=0,samples=[dict(local=0)])
        hints = [(self.center,30)]*26
        hints[10] = None
        chosen = set(tr.schedule(s,hints))
        self.assertTrue({101,103,106,110,112,126} <= chosen)
        self.assertNotIn(111,chosen)
        self.assertEqual(len(list(tr.schedule(s,[(self.center,6)]*26))),26)

    def test_source_trust(self):
        for src in ("../game","..","C:/demo","X\\work"):
            with self.assertRaises(ValueError):
                worker.video_path(Path("."),src)

    def test_time_only(self):
        r = dict(schema="cs2-projection/1",resolution=[1920,1080],fps=120,tick_rate=64,
                 round=1,storyboard="id",segments=[dict(index=i,source="absent",shot="S01",kind="pov",
                 target="actor",first=0,count=3,fps=240,mode=m,a=0,b=1)
                 for i,m in enumerate(("pov","archive","missing"))])
        report = worker.process(None,r)
        self.assertTrue(all("rows" not in s for s in report["segments"]))
        self.assertIn("跳过 3 段",tracking_run.page(r,report))
