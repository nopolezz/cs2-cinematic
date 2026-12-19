"""Independent D1/D2 controls. No game or third-party footage required."""
import contextlib
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import edit
try:
    import cv2 as cv
except ModuleNotFoundError:
    cv=None
else:
    import numpy as np
    import structure_texture as st
    import structure_worker as sw


class Routing(unittest.TestCase):
    def test_opt_in(self):
        self.assertFalse(edit.parse_args(["plan"]).check_structure)
        base=["plan","--check-structure"]
        self.assertTrue(edit.parse_args(base).check_structure)
        for extra in (["--render"],["--check-clearance"],["--check-sources"],
                      ["--include-history"],["--legacy-timing"],["--match","timeline"]):
            with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                edit.parse_args(base+extra)


@unittest.skipUnless(cv is not None,"use tracking-v1")
class Structure(unittest.TestCase):
    def setUp(self):
        cv.setNumThreads(2)
        self.image=np.random.default_rng(123).integers(0,255,(270,480,3),np.uint8)
        self.black=np.zeros_like(self.image)

    def scan(self,frames,first=711):
        scanner=st.Scanner(first,len(frames),480)
        for j,im in enumerate(frames):
            scanner.add(first+j,im)
        return scanner.finish()

    def test_blank_and_first_and_last(self):
        frames=[self.black]+[self.image]*20+[self.black+255]
        r=self.scan(frames)
        flags=r["d1"]["flags"]
        self.assertEqual((flags[0]["raw"],flags[0]["codes"]),(711,["black"]))
        self.assertEqual((flags[-1]["raw"],flags[-1]["codes"]),(732,["white"]))
        self.assertNotIn("plane",r["d2"]["samples"][0])
        self.assertEqual(self.scan([self.black+94])["d1"]["flags"][0]["codes"],["uniform"])

    def test_single_flash_not_skipped(self):
        frames=[self.image]*50
        frames[7]=self.black
        r=self.scan(frames)
        self.assertEqual(r["d1"]["count"],50)
        self.assertIn(718,[f["raw"] for f in r["d1"]["flags"] if "black" in f["codes"]])
        self.assertIn(718,[s["raw"] for s in r["d2"]["samples"]])

    def test_corner_patch(self):
        patch=self.image.copy()
        patch[-54:,-120:]=0
        r=self.scan([self.image]*24+[patch]+[self.image]*24)
        flags=r["d1"]["flags"]
        self.assertEqual(flags[0]["codes"],["patch"])
        self.assertEqual(flags[0]["tiles"],[38,39])

    def test_black_edge_present_at_first_frame(self):
        wedge=self.image.copy()
        # The corner itself stays visible. Both edges meet a black diagonal.
        cv.fillConvexPoly(wedge,np.int32([[205,269],[479,146],[479,195],[335,269]]),(0,0,0))
        w,=self.scan([wedge]*60)["d1"]["edge_black"]
        self.assertEqual((w["start"],w["last"],w["samples"],w["peak"]),(711,770,60,711))
        self.assertGreater(w["area"],.05)
        self.assertEqual(w["box"][2:],[480,270])

    def test_ignore_bars_darkness_and_discontinuous_blocks(self):
        bars=self.image.copy()
        bars[:34]=bars[-34:]=bars[:,:45]=bars[:,-45:]=0
        patch=self.image.copy()
        patch[-80:,-125:]=0
        reverse=cv.flip(patch,-1)
        for image in (bars,self.black,patch//5):
            self.assertFalse(self.scan([image]*61)["d1"]["edge_black"])
        frames=[patch]*59+[reverse]*35+[self.image]+[reverse]*30
        self.assertFalse(self.scan(frames)["d1"]["edge_black"])
        self.assertEqual(self.scan([patch]*60)["d1"]["edge_black"][0]["box"],[355,190,480,270])

    def test_cut_and_overlap(self):
        parts=[dict(index=1,first=0,count=6,fps=240),dict(index=2,first=6,count=5,fps=240),
               dict(index=3,first=8,count=3,fps=240),dict(index=4,first=24,count=2,fps=240)]
        self.assertEqual(sw.ranges(parts),[[0,11],[24,26]])
        seq=[(n,self.image if n<6 or n>=24 else 255-self.image) for n in [*range(11),24,25]]
        result=sw.scan_parts(parts,seq)
        self.assertEqual(sum(r["d1"]["count"] for r in result),16)
        for r in result:
            self.assertFalse(r["d1"]["flags"])
            self.assertNotIn("reference",r["d2"]["samples"][0])
        with self.assertRaises(ValueError):
            sw.scan_parts(parts,seq[:-1])

    def test_sparse_cannot_establish_plane(self):
        r=self.scan([self.black]*20)
        self.assertEqual(r["d2"]["planes"],{"sparse":2})
        self.assertNotIn("expansion",r["d2"]["counts"])

    def test_fit_and_scale_with_outliers(self):
        rng=np.random.default_rng(7)
        p=rng.uniform([90,55],[390,215],(80,2)).astype(np.float32)
        d=rng.integers(0,255,(80,32),dtype=np.uint8)
        q=np.float32((p-[240,135])*1.31+[240,135])
        q[:10]=q[:10][::-1]
        fit=st.fit_plane((p,d),(q,d))
        self.assertEqual(fit["state"],"supported")
        self.assertAlmostEqual(fit["scale"],1.31,places=2)
        self.assertLess(fit["ratio"],1.)
        self.assertEqual(st.fit_plane((p/20,d),(q/20,d))["state"],"limited")

    def test_no_alert_from_static_plane(self):
        result=self.scan([self.image]*35)
        self.assertTrue(result["d2"]["planes"].get("supported"))
        self.assertFalse(result["d2"]["counts"])
        self.assertFalse(result["d1"]["flags"])

    def test_expansion_needs_spatial_support(self):
        def probe(scale,coverage=16,state="supported"):
            sample=dict(bands=[4,3,2],points=140,occupied=list(range(16)),repetition=.1,
                        plane=dict(state=state,ratio=.9,coverage=coverage,scale=scale))
            return st.evaluate([sample])["samples"][0]["signals"]
        self.assertEqual(probe(1.31),["expansion"])
        self.assertFalse(probe(1.015))
        self.assertFalse(probe(1.31,coverage=5))
        self.assertFalse(probe(1.31,state="limited"))

    def test_texture_and_feature_loss(self):
        smooth=cv.GaussianBlur(self.image,(37,37),9)
        r=self.scan([self.image]*24+[smooth]*12+[self.image]*24)
        self.assertIn("texture_loss",r["d2"]["counts"])
        self.assertIn("feature_loss",r["d2"]["counts"])

    def test_periodic_texture(self):
        pattern=np.tile(self.image[:48,:48],(6,10,1))[:270,:480].copy()
        r=self.scan([self.image]*24+[pattern]*16+[self.image]*24)
        self.assertIn("repeated_texture",r["d2"]["counts"])
        self.assertEqual(st.repetition(self.black[:,:,0]),0.)
        self.assertFalse(self.scan([pattern]*36)["d2"]["counts"])

    def test_report(self):
        import structure_view
        clip=dict(index=1,first=711,count=1,fps=480,kind="pov",shot="<s>",source="<src>",
                  **self.scan([self.black]))
        page=structure_view.page(dict(round=3,sources=1,scanned=1,decoded=1,clips=[clip]))
        for word in ("&lt;s&gt;","&lt;src&gt;","第 711 帧","近黑","0 / 0"):
            self.assertIn(word,page)

    def test_wrong_index_shape_and_incomplete(self):
        scanner=st.Scanner(3,5,240)
        with self.assertRaises(ValueError):
            scanner.add(5,self.black)
        with self.assertRaises(ValueError):
            scanner.add(3,self.black[:100])
        with self.assertRaises(ValueError):
            scanner.finish()
