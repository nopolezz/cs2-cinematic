from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
from finish import camera_zoom, configure, settings
from edit import parse_args


class FinishTest(unittest.TestCase):
    def test_default_finish_no_proof(self):
        for argv in (["plan.json"],["--render","--","plan.json"],
                     ["plan.json","--finish","--render"],["plan.json","--focus","look.json"]):
            args=parse_args(argv)
            self.assertTrue(args.finish)
            self.assertEqual(args.render,"--render" in argv)
            self.assertFalse(args.proof)
        self.assertFalse(parse_args(["plan.json","--base","--render"]).finish)
        self.assertTrue(parse_args(["plan.json","--proof"]).proof)

    def test_focus_follows_direction(self):
        r=dict(clips=[dict(shot="S01",kind="shoulder"),dict(shot="S02",kind="pov")])
        configure(r,{"S01":{"start":[.33,.46,.2,.3]},"S02":{"push":.04}})
        a,b=r["clips"]
        self.assertTrue(a["focus"]["rack"])
        self.assertEqual(a["focus"]["start"][0],.33)
        self.assertEqual(b["focus"]["push"],.04)
        self.assertEqual(b["focus"]["blur"],0)
        self.assertEqual(r["finish"],"opencl-1")

    def test_v3_default_ranges_and_overrides(self):
        kinds=("flash_low","blinded","identity","shoulder","reverse","finish","runner","pov")
        r=dict(clips=[dict(shot=str(i),kind=k) for i,k in enumerate(kinds)])
        configure(r,{})
        self.assertEqual(r["quality_profile"],"cinematic-v3")
        focus={c["kind"]:c["focus"] for c in r["clips"]}
        self.assertEqual([focus[k]["blur"] for k in kinds[:4]],[.95,1.9,1.8,1.45])
        for k in kinds[:-1]:
            self.assertLessEqual(focus[k]["blur"],2)
            self.assertGreaterEqual(min(focus[k]["start"][2],focus[k]["end"][2]),.35)
        self.assertTrue(focus["shoulder"]["rack"])
        self.assertEqual(focus["pov"]["blur"],0)
        self.assertEqual(settings("shoulder",{"blur":0}),dict(focus["shoulder"],blur=0))
        self.assertEqual(settings("identity",{"blur":5})["blur"],5)

    def test_camera_framing(self):
        for n in (0,1,49,99):
            self.assertEqual(camera_zoom("pov",n,100),1)
            self.assertGreater(550-540/camera_zoom("identity",n,100),31)
        self.assertGreater(camera_zoom("shoulder",0,100),camera_zoom("shoulder",49,100))
        self.assertLess(camera_zoom("identity",0,100),camera_zoom("identity",49,100))
        self.assertAlmostEqual(camera_zoom("finish",0,1),1.062)

    def test_invalid_focus(self):
        for bad in [{"blur":float("nan")},{"start":[.4,.5,0,.1]},{"lift":2},{"push":.9},
                    {"rack":1},{"end":[0,0]},{"unknown":False}]:
            with self.assertRaises(ValueError):
                settings("reverse",bad)
        with self.assertRaises(ValueError):
            settings("pov",{"blur":3})

    def test_reject_skipped_shot(self):
        with self.assertRaises(ValueError):
            configure(dict(clips=[]),{"S09":{"push":.01}})
