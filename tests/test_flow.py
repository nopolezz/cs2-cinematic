"""D3-A/B regression controls. No game files or pretrained models."""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import edit
import flow_view
try:
    import cv2 as cv
except ModuleNotFoundError:
    cv=None
else:
    import numpy as np
    import flow_fit as ff
    import flow_scan as fs
    import structure_worker as sw


class Routing(unittest.TestCase):
    def test_opt_in(self):
        self.assertFalse(edit.parse_args(["plan"]).check_motion)
        base=["plan","--check-motion"]
        self.assertTrue(edit.parse_args(base).check_motion)
        for extra in (["--render"],["--check-clearance"],["--check-sources"],["--check-structure"],
                      ["--include-history"],["--legacy-timing"],["--match","timeline"],["--batch-report","x"]):
            with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                edit.parse_args(base+extra)


@unittest.skipUnless(cv is not None,"tracking-v1 only")
class MotionTests(unittest.TestCase):
    def setUp(self):
        cv.setNumThreads(2)
        cv.setRNGSeed(0)
        rng=np.random.default_rng(345)
        self.a,self.b=[cv.GaussianBlur(rng.integers(0,255,(270,480,3),np.uint8),(5,5),1) for _ in range(2)]

    def scan(self,frames,fps=240):
        scanner=fs.Motion(dict(first=100,count=len(frames),fps=fps,kind="other"))
        for n,frame in enumerate(frames):
            scanner.add(100+n,frame)
            self.assertLessEqual(len(scanner.cache),fps//15+fps//120)
        result=scanner.finish()
        json.dumps(result,allow_nan=False)
        return result["motion"]

    def test_temporal_gaps(self):
        for fps in (240,480):
            n=fps//15
            result=self.scan([self.a]*(n+1)+[self.b],fps)
            row=result["rows"][-1]
            self.assertEqual([p["gap"] for p in row["pairs"]],[1,n//8,n//4,n//2,n])
            self.assertEqual(row["raw"],101+n)
            self.assertEqual(row["state"],"break")

    def test_blank_not_a_break(self):
        m=self.scan([self.a*0]*12)
        self.assertEqual(m["states"],{"start":1,"unknown":11})

    def test_first_single_last(self):
        self.assertEqual(self.scan([self.a])["states"],{"start":1})
        self.assertEqual(self.scan([self.a,self.a])["states"],{"start":1,"continuous":1})
        m=self.scan([self.a]*7,480)
        self.assertEqual(m["rows"][-1]["raw"],106)

    def test_static_and_translation(self):
        m=self.scan([np.roll(self.a,i,1) for i in range(20)])
        self.assertNotIn("break",m["states"])
        last=next(r for r in m["rows"] if r["raw"]==116)
        self.assertAlmostEqual(last["speed_px_s"],240,delta=5)
        self.assertLess(last["accel_px_s2"],300)
        self.assertLess(last["pairs"][1]["drift_px"],1)

    def test_combined_motion(self):
        for angle,zoom in [(0,1.05),(4,1.03)]:
            pts=ff.GRID
            mat=cv.getRotationMatrix2D((240,135),angle,zoom)
            moved=np.float32(pts@mat[:,:2].T+mat[:,2])
            moved[:4]=moved[:4][::-1]
            _,stats=ff.fit(pts,moved)
            self.assertEqual(stats["model"],"similarity")
            self.assertAlmostEqual(stats["scale"],zoom,places=3)
            self.assertAlmostEqual(stats["angle"],-angle,places=2)

    def test_perspective_and_affine(self):
        for mat,kind in [([[1,.08,-8],[0,1,0],[0,0,1]],"affine"),
                         ([[1,0,0],[0,1,0],[.0008,0,1]],"projective")]:
            moved=ff.warp(np.float64(mat),ff.GRID)
            _,stats=ff.fit(ff.GRID,moved)
            self.assertEqual(stats["model"],kind)

    def test_tiny_region_cannot_explain_background(self):
        pts=ff.GRID/10
        self.assertIsNone(ff.fit(pts,pts+1)[0])

    def test_mask_and_corner_distribution(self):
        m=ff.background(True,[[0,0,400,400]])
        self.assertEqual([m[35,35],m[135,240],m[28,470],m[258,220]],[0]*4)
        pts=ff.select(cv.cvtColor(self.a,cv.COLOR_BGR2GRAY),m)
        self.assertLessEqual(np.bincount(ff.bins(pts)).max(),16)
        self.assertTrue(np.all(m[pts[:,1].astype(int),pts[:,0].astype(int)]))

    def test_drift(self):
        a=np.eye(3)
        a[0,2]=4
        self.assertAlmostEqual(fs.compare([a,a],a@a),0.)
        self.assertAlmostEqual(fs.compare([a,a],a),4.)
        self.assertIsNone(fs.compare([None,a],a))
        a[0,2]=600
        self.assertIsNone(fs.compare([a],a))

    def test_normal_cut_is_independent(self):
        parts=[dict(index=n,first=4*n,count=4,fps=240,kind="pov",mask_mode="pov",
                    source="<src>",shot="<s>") for n in range(2)]
        clips=sw.scan_parts(parts,enumerate([self.a]*4+[self.b]*4),fs.Motion)
        for clip in clips:
            self.assertEqual(clip["motion"]["rows"][0]["state"],"start")
            self.assertNotIn("break",clip["motion"]["states"])
        html=flow_view.page(dict(round=3,clips=clips,sources=1,scanned=8))
        self.assertIn("&lt;s&gt;",html)
        self.assertNotIn("<s>",html)

    def test_incomplete_and_wrong_shape(self):
        sc=fs.Motion(dict(first=0,count=2,fps=480,kind="pov"))
        with self.assertRaises(ValueError):
            sc.add(0,self.a[:33])
        sc.add(0,self.a)
        with self.assertRaises(ValueError):
            sc.finish()
