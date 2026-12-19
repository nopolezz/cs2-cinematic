"""Offline replacement guardrails and local render evidence."""
import unittest
from copy import deepcopy
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import sequence
import trial
import trial_plan as plan
import trial_qc as qc
import trial_render as render
import trial_view as view


def timeline():
    clips=[dict(shot=f"S{i+1:02}",source="original",kind="pov",origin=100,first=i*240,count=240,
                fps=240,lo=100+i*64,hi=164+i*64,a=120*i,b=120*i+120,n=120,
                edges=list(range(0,241,2)),hits=[],moments={},post=dict(shutter=270),
                focus={},sequence=dict(id=1),rhythm=dict(events=[["fire",132+i*64]],
                vectors=[],fast_frames=0,slow_frames=0)) for i in range(5)]
    return dict(clips=clips,frames=600,fps=120,finish="opencl-1",quality_profile="cinematic-v3",
                overlays=[dict(start=300,n=20)],kills=[132],rhythm=dict(cuts=sequence.review(clips),
                motion_frames=0,fast_frames=0,slow_frames=0,audio="native-pcm"))


class Trial(unittest.TestCase):
    def setUp(self):
        self.base=timeline()
        self.new=deepcopy(self.base)
        self.x=self.new["clips"][1]
        self.x["source"]="candidate"
        self.z=dict(sampled=120,read=240,frames=120,shutter=270,motion=[],
                    probes=[dict(n=n,lens_delta=1) for n in (0,60,119)])

    def verify(self):
        plan.validate(self.base,self.new,1,deepcopy(self.x))

    def test_allowed(self):
        self.verify()
        self.assertEqual(self.base["clips"][1]["source"],"original")

    def test_whole_combat(self):
        self.assertEqual(plan.area(self.base,2)["frames"],600)

    def test_boundaries(self):
        for c in self.base["clips"]:
            c["kind"]="finish"
        for i,n in ((0,240),(2,360),(4,240)):
            self.assertEqual(plan.area(self.base,i)["frames"],n)
        self.assertFalse(plan.area(self.base,0)["layers"])
        self.assertTrue(plan.area(self.base,2)["layers"])

    def test_drift(self):
        for obj,key,val in [(self.new,"fps",60),(self.new,"frames",601),(self.new,"kills",[]),
                (self.new,"overlays",[]),(self.x["post"],"shutter",180),
                (self.new["clips"][2],"source","oops"),(self.x,"a",121),
                (self.new["rhythm"],"audio","stretch"),(self.new["rhythm"],"motion_frames",2),
                (self.x["rhythm"],"events",[]),(self.x,"lo",165)]:
            with self.subTest(key=key):
                old=obj[key]
                obj[key]=val
                with self.assertRaises(ValueError):
                    self.verify()
                obj[key]=old

    def test_action_drift_with_valid_endpoints(self):
        self.x["edges"]=list(range(61))+[60+3*i for i in range(1,61)]
        with self.assertRaisesRegex(ValueError,"关键动作"):
            self.verify()

    def test_readback(self):
        render.check_receipt(self.x,self.z)
        for key,value in (("read",0),("sampled",0),("frames",119),("shutter",360),
                          ("motion",[[0,1,2]]),("probes",[]),("probes",self.z["probes"]*2)):
            with self.subTest(key=key),self.assertRaises(ValueError):
                render.check_receipt(self.x,dict(self.z,**{key:value}))

    def test_missing_motion_probe(self):
        self.z["motion"]=self.x["rhythm"]["vectors"]=[[60,3,2]]
        with self.assertRaises(ValueError):
            render.check_receipt(self.x,self.z)
        self.z["probes"][1]["changed"]=13
        render.check_receipt(self.x,self.z)

    def test_logo(self):
        with self.assertRaises(ValueError):
            render.graphics(dict(card_style="custom"),None,None)
        with self.assertRaises(ValueError):
            render.graphics(dict(card_style="default",card_asset_sha256="missing"),None,None)

    def test_visual_risk(self):
        a=dict(luma=80,gradient=5,sharp=20,chroma=15)
        self.assertFalse(qc.relative(a,a))
        self.assertEqual(len(qc.relative(a,dict(luma=150,gradient=1,sharp=5,chroma=0))),3)

    def test_masks_and_flash(self):
        v={k:np.ones(120) for k in ("luma","sharp","gradient","chroma","bright")}
        v.update(frame=np.arange(120),dark=np.zeros(120),panel=np.zeros(120,dtype=bool),mad=np.ones(120))
        self.assertFalse(qc.measurements(v,0,120,"blinded")["flags"])
        v["panel"][30:43]=True
        v["mad"][1:]=0
        flags=qc.measurements(v,0,120,"finish")["flags"]
        self.assertEqual([(f["kind"],f["start"],f["last"]) for f in flags],
                         [("白屏",0,119),("面板",30,42),("冻结",0,119)])

    def test_plan_only(self):
        args=trial.parse(["plan","--storyboard","board","--versions","versions"])
        self.assertFalse(args.survey or args.preview)
        p=dict(shot="S01",index=1,status="trial",area=plan.area(self.base,0),why="ok",
               shutter=270,speed_changed=False,guards_changed=True,notes=[])
        h=view.page(dict(pairs=[p],round=2,preview=False))
        self.assertIn("未试渲染",h)
        self.assertNotIn("<video",h)
