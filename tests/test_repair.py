"""03-1/2 offline contracts and synthetic faults, no CS2 or third-party assets."""
import contextlib
from copy import deepcopy
import io
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import repair
import repair_camera as rc
import repair_policy as rp


class Repair(unittest.TestCase):
    def setUp(self):
        self.s=dict(id="S01",kind="shoulder",in_tick=100,out_tick=200,event_tick=150,priority="B")
        self.d=dict(id="S01",kind="shoulder",level="required",locks=[],camera=dict(move="shoulder"),
                    allow=["height","distance","fov","focus","cut","grade","pace"],purpose="越肩")
        self.c=dict(shot="S01",source="abc",first=0,count=300,fps=240,index=1,mask="archive",
                    origin=100,queue=[],events=[])
        self.plan=dict(sha256="a",round=3,shots=[self.s])
        self.board=dict(digest="b",stage="review",shots=[self.d])
        self.review=dict(schema="cs2-review/1",clips=[self.c],storyboard="b",sha256="a",round=3)
        self.motion=dict(schema="cs2-motion/2",storyboard="b",sha256="a",round=3,
                         clips=[dict(self.c,mask_mode="archive",kind="shoulder")])

    def solve(self,issue,**kwargs):
        return rp.decision(self.s,self.d,self.c,dict(issue=issue,first=0,last=299,**kwargs))

    def test_never_records(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for flag in ("--record","--render","--apply","--resume"):
                with self.assertRaises(SystemExit):
                    repair.parse(["p","--review","r","--storyboard","b",flag])

    def test_proposal_limits(self):
        self.assertEqual(self.solve("dark",factor=.31)["action"],"review")
        self.assertEqual(self.solve("bright")["proposal"]["ev"],-.2)
        self.assertEqual(self.solve("small",factor=1.03)["action"],"post")
        self.assertEqual(self.solve("small",factor=1.08)["action"],"camera")
        self.assertEqual(self.solve("framing",offset=[.04,0])["action"],"camera")
        self.assertEqual(self.solve("framing",offset=[.02,0])["proposal"]["kind"],"reframe")

    def test_focus_preserves_post(self):
        self.d["post"]=dict(shutter=270,gain_db=-4,focus=dict(start=[.3,.5,.2,.2]))
        old=deepcopy(self.d)
        proposal=self.solve("focus",offset=[.03,0])["proposal"]["post"]
        self.assertEqual(proposal["focus"]["start"],[.33,.5,.2,.2])
        self.assertEqual((proposal["shutter"],proposal["gain_db"]),(270,-4))
        self.assertEqual(old,self.d)

    def test_clock(self):
        trim=self.solve("hold",factor=.1,edge="end")["proposal"]["post"]["trim"]
        self.assertEqual(trim,[100,174])
        self.assertEqual(self.solve("pace",factor=.85)["action"],"post")
        for c in (dict(protection={"ticks":[150]}),dict(locks=["保留入场"])):
            self.d.update(c)
            self.assertEqual(self.solve("hold",factor=.1,edge="start")["action"],"review")
            self.assertEqual(self.solve("pace",factor=1.1)["action"],"review")
            self.d.pop("protection",None)

    def test_no_auto_pov_or_shared_clock(self):
        self.c["multiple"]=True
        self.assertEqual(self.solve("pace",factor=1.1)["action"],"review")
        self.s["kind"]=self.d["kind"]="pov"
        self.assertEqual(self.solve("wall")["action"],"review")
        self.assertEqual(self.solve("focus",offset=[.02,.02])["action"],"blocked")
        self.assertFalse(rc.permitted(self.d))

    def test_levels(self):
        for k in rp.NORMAL:
            self.assertEqual(self.solve(k)["level"],0)
        for k in rp.TECH:
            self.assertEqual(self.solve(k)["level"],3)
        self.assertEqual(self.solve("audio")["proposal"]["preserve_speed"],True)

    def test_locks(self):
        self.d["locks"]=["固定高度"]
        self.d["camera"]["distance"]=[150,80]
        self.assertEqual(rc.permitted(self.d),["fov"])
        self.d["camera"]={"move":"locked"}
        self.assertEqual(self.solve("wall")["action"],"blocked")
        self.d["allow"]=[]
        self.assertEqual(self.solve("dark")["action"],"blocked")

    def test_variant_constraints(self):
        self.s.update(kind="flash_low",point=[0,0,1])
        spec=dict(move="two_shot",distance=[105,105],angle=[20,20],side="right")
        self.d.update(kind="flash_low",camera=spec)
        base=rc.cam.settings(self.s,spec)
        options=list(rc.variants(self.s,self.d,base,"obstruction"))
        self.assertTrue(options)
        for delta,_,cfg in options:
            self.assertEqual(set(delta),{"height"})
            self.assertLessEqual(max(cfg["height"]),36)
            for k in ("distance","angle","side","move","fov"):
                self.assertEqual(cfg[k],base[k])

    def test_invalid_observations(self):
        item=dict(index=1,source="abc",first=7,last=99,issue="focus",offset=[0,.01],evidence="复核")
        data=dict(schema="cs2-observations/1",review_digest="v",observations=[item])
        self.assertEqual(rp.verified(data,self.review,"v")[1],[item])
        with self.assertRaises(ValueError):
            rp.verified(data,self.review,"other")
        for x in (dict(first=-1),dict(source="zzz"),dict(last=300),dict(index=0),
                  dict(offset=[0,float("nan")]),dict(issue="record"),dict(evidence=" ")):
            with self.assertRaises(ValueError):
                rp.verified(dict(data,observations=[dict(item,**x)]),self.review,"v")

    @patch("repair.storyboard.check")
    def test_wrong_provenance(self,_):
        for edit in (dict(round=5),dict(sha256="x"),dict(storyboard="c"),dict(clips=[]),
                     dict(clips=[dict(self.c,first=2)])):
            with self.assertRaises(ValueError):
                repair.build(self.plan,self.board,dict(self.review,**edit),self.motion,None)

    @patch("repair.storyboard.check")
    def test_no_silent_retake(self,_):
        self.c["events"]=[dict(start=9,last=11,level="priority",reasons=["break"])]
        self.c["queue"]=repair.review_run.queue(self.c["events"],240)
        obs=dict(schema="cs2-observations/1",review_digest=repair.storyboard.digest(self.review),
                 observations=[dict(index=1,source="abc",first=9,last=11,issue="normal",evidence="复看")])
        r=repair.build(self.plan,self.board,self.review,self.motion,None,obs)
        self.assertFalse(r["record_authorized"] or r["applied"] or r["library"])
        self.assertEqual(r["levels"],{"2":1})
        self.assertEqual(r["actions"],{"keep":1,"review":1})

    def test_geometry_fails_closed(self):
        cfg=dict(move="two_shot")
        metrics=dict(event_edge=.5,max_edge=.6,off_center=0,unsupported=0,gaps=0,peak_turn=20)
        geo=dict(complete=False,counts={"target.near_clip":1},checked=6)
        preview=dict(states={},samples=[dict(tick=150,target=dict(state="inside",clipped=[1,1,50,90]),
                                             event_point=[2100,90])])
        with patch("repair_camera.director.grade",return_value=(metrics,[])), \
             patch("repair_camera.cam.inspect",return_value={}), \
             patch("repair_camera.projection.preview",return_value=preview), \
             patch("repair_camera.clearance.check_path",return_value=geo):
            result=rc.inspect(self.s,self.d,cfg,[],[],None)
            self.assertGreaterEqual(len(result["blocked"]),3)
