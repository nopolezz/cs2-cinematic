"""Behavior checks for offline intent extraction and multi-region evidence."""
from pathlib import Path
from contextlib import redirect_stderr
import io
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import edit
import subject_policy as rules
import occlusion_view as view
try:
    import cv2 as cv
except ModuleNotFoundError:
    cv = None
else:
    import numpy as np
    import occlusion as oc


def shot(kind="identity"):
    return dict(id="S50",kind=kind,purpose="入场",framing="主体入画",event_tick=444,
                target="A",focus="B",locks=["keep"],protection=dict(interval=[400,450]))


class Intent(unittest.TestCase):
    def test_cli_exclusive_and_opt_in(self):
        base = ["p","--storyboard","b"]
        self.assertFalse(edit.parse_args(base+["--projection"]).check_occlusion)
        args = edit.parse_args(base+["--check-occlusion"])
        self.assertTrue(args.projection and args.track_subjects)
        for bad in (["p"],base+["--render"],base+["--track-subjects"],base+["--legacy-timing"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                edit.parse_args(bad+["--check-occlusion"])

    def test_focus_and_action(self):
        self.assertEqual(rules.policy(shot("shoulder"))["protected"],["shoulders","focus"])
        self.assertIn("action_cover",rules.policy(shot("blinded"))["allowances"])
        self.assertIn("grenade",rules.policy(shot("flash_low"))["manual"])
        self.assertEqual(rules.policy(shot("pov"))["protected"],[])
        self.assertEqual(rules.policy(shot("unknown"))["intent"],"unclassified")
        s = dict(shot("finish"),framing="近景，面部避开进度条")
        self.assertEqual(rules.policy(s)["protected"],["head"])

    def test_no_mutation_or_mismatch(self):
        s = shot()
        b = dict(shots=[s],digest="ab")
        p = dict(storyboard="ab",segments=[dict(s,shot=s["id"])])
        r = rules.profiles(b,p)[0]
        r["locks"].clear()
        r["protection"]["interval"].clear()
        self.assertEqual(s,shot())
        for other in [dict(p,storyboard="cd"),dict(p,segments=[dict(s,shot="S50",focus="C")])]:
            with self.assertRaises(ValueError):
                rules.profiles(b,other)

    def test_html_no_samples_and_escape(self):
        policy = rules.policy(dict(shot(),purpose="<img src=x>"))
        r = dict(round=3,segments=[dict(policy=policy,shot="S50",samples=[],events=[],coverage={}),{}])
        page = view.page(r)
        self.assertNotIn("<img src=x>",page)
        self.assertIn("无可用测点",page)


@unittest.skipUnless(cv is not None,"use tracking-v1")
class MultiRegion(unittest.TestCase):
    def pose(self):
        marks = dict(head=[200,100],chest=[200,200],hip=[200,280],left=[160,170],right=[240,170],
                     knee_l=[180,350],knee_r=[220,350])
        return dict(target=dict(state="inside",marks=marks,clipped=[120,60,280,400]))

    def test_head_offset_does_not_move_body(self):
        pose = self.pose()
        a = oc.regions(pose,dict(state="located",head=[220,100]))
        b = oc.regions(pose,dict(state="tracked",head=[240,110]))
        self.assertNotEqual(a.pop("tracked_head"),b.pop("tracked_head"))
        self.assertEqual(a,b)
        self.assertTrue(all(a[k]["state"]=="sample" for k in oc.ZONES))
        self.assertEqual(a["focus"]["state"],"unavailable")
        self.assertEqual(oc.bounds((50,20),3,4)["state"],"tiny")
        self.assertEqual(oc.bounds((-10,50),40,30)["state"],"cropped")
        self.assertEqual(oc.bounds((2100,50),40,30)["state"],"outside")

    def test_no_interpolation_or_missing_track_as_evidence(self):
        missing = dict(target=dict(state="outside_track"))
        s = dict(fps=240,raw_projection=[self.pose(),self.pose(),missing,self.pose(),self.pose()])
        t = dict(rows=[dict(raw=raw,state=state,head=[200,100]) for raw,state in enumerate(
            ["located","interpolated","excluded","unsampled","tracked"],100)])
        calls = []
        def image(raw):
            calls.append(raw)
            return np.full((1080,1920,3),126,np.uint8)
        rows = oc.measure(s,t,image)
        self.assertEqual(calls,[100,104])
        self.assertNotEqual(rows[0]["block"],rows[1]["block"])
        self.assertNotIn("flow_from",rows[1])
        oc.compare(rows,240,rules.policy(shot()))
        self.assertNotIn("reference",rows[0])

    def test_background_motion_and_feature_loss(self):
        base = dict(state="sample",box=[20,20,60,60],tone=[20,30,40],chroma=[127,128],
                    texture=15,edges=.08)
        z = dict(base,features=25,retained=4,projection_delta=31,background_delta=1,tone=[98,104,110])
        oc.local_flags(z,base)
        self.assertTrue({"background","appearance","loss"}<=set(z["flags"]))
        z = dict(base,features=25,retained=20,projection_delta=2,background_delta=12)
        oc.local_flags(z,base)
        self.assertEqual(z["flags"],["follows"])

    def test_optical_flow_translation_on_texture(self):
        src = np.random.default_rng(123).integers(0,255,(260,460),dtype=np.uint8)
        dst = np.roll(src,3,axis=1)
        prev = dict(chest=dict(state="sample",box=[300,200,420,340]))
        now = dict(chest=dict(state="sample",box=[306,200,426,340]))
        oc.motion(src,dst,prev,now,[240,160,450,360])
        z = now["chest"]
        self.assertLess(z["projection_delta"],1)
        self.assertLess(z["background_delta"],1)
        self.assertGreater(z["retained"],10)

    def test_context_cannot_create_visual_evidence(self):
        row = dict(raw=100,signal="head_gap",background=[],changed=[],follows=[],
                   zones=dict(head=dict(flags=[])),reason="appearance_change",protected_changes=[])
        both = [row,row]
        group = [row,dict(row,raw=104)]
        def hint(kind):
            return oc.explain(group,both,both,rules.policy(shot(kind)))["hint"]
        self.assertEqual(hint("blinded"),"unknown")
        for r in group:
            r["follows"] = ["chest","torso"]
        self.assertEqual(hint("blinded"),"action_candidate")
        self.assertEqual(hint("identity"),"local_candidate")
        for r in group:
            r.update(background=["head","chest"],changed=["head","chest"])
        self.assertEqual(hint("identity"),"environment_candidate")
        self.assertEqual(oc.explain(group,[],both,rules.policy(shot()))["hint"],"entry_candidate")
        self.assertEqual(oc.explain(group,[],[],rules.policy(shot()))["hint"],"environment_candidate")

    def test_illumination_normalization(self):
        a,b = [dict(box=[0,0,28,28]) for _ in range(2)]
        im = np.full((28,28,3),100,np.uint8)
        oc.describe(im,a,100)
        oc.describe(im+50,b,150)
        self.assertLess(oc.difference(a,b),1)
