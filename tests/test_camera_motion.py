"""Offline 01-B trajectory, storyboard, and batch boundary regression tests."""
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import batch
import batch_view
import camera_motion as cm
import capture
import director as d
import storyboard as sb
from test_batch import plan


def fixture():
    p=plan()
    p.update(kills=[],card="ID",highlights=dict(multikill=None,clutch_state=None))
    for s in p["shots"]:
        s.update(priority="A",event_tick=532,point=[250,0,5],focus="8")
        for row in s["tracks"][0]["points"]:
            row.update(yaw=179 if row["tick"]<532 else -179,pitch=3)
        s["tracks"]=s["tracks"][:1]+[dict(id="8",points=[dict(x,xyz=[300,6,0]) for x in s["tracks"][0]["points"]])]
    p["shots"][1].update(kind="pov")
    p["takes"][1].update(kind="pov")
    return p


class Motion(unittest.TestCase):
    def setUp(self):
        self.plan=fixture()
        self.s=self.plan["shots"][0]

    def make(self, spec, **fields):
        choice=dict(camera=spec,direct_next="S02")
        choice.update(fields)
        return sb.build(self.plan,{"shots":{"S01":choice}},stage="review")

    def test_profiles_and_endpoints(self):
        for name in cm.MOVES:
            with self.subTest(name=name):
                spec=dict(move=name)
                if name=="match":
                    spec["match_tick"]=516
                board=self.make(spec)
                one,pov=batch.prepare(self.plan,None,None,board=board)
                keys=one["job"]["keys"]
                self.assertEqual(keys,capture.job(self.plan,"S01",one["override"])["keys"])
                self.assertEqual((keys[0]["tick"],keys[-1]["tick"]),(500,564))
                self.assertIn(532,[k["tick"] for k in keys])
                self.assertEqual(pov["job"]["keys"],[])
                self.assertEqual(one["camera"]["selected"]["params"]["move"],name)
                if name=="match":
                    k=next(k for k in keys if k["tick"]==516)
                    self.assertLess(abs(d.angle(d.bearing(k["xyz"],k["look_at"]),180)),.01)
                    v=k["xyz"];a=k["look_at"]
                    self.assertAlmostEqual(math.degrees(math.atan2(v[2]-a[2],math.dist(v[:2],a[:2]))),3,places=2)
                if name=="two_shot":
                    self.assertEqual(len(json.loads(batch_view.plot(one))[0]),11)
                    self.assertLess(one["camera"]["selected"]["metrics"]["event_edge"],1)

    def test_locked_exact_and_wrong_source(self):
        spec=dict(move="locked",sha256=self.plan["sha256"],shot="S01",
                  keys=[dict(k,fov=55,roll=0) for k in self.s["camera"]["keys"]])
        b=self.make(spec)
        one=batch.prepare(self.plan,["S01"],None,board=b)[0]
        self.assertEqual(one["job"]["keys"],spec["keys"])
        self.assertEqual(one["camera"]["backups"],[])
        for bad in [dict(sha256="b"*64),dict(shot="S03"),dict(keys=spec["keys"][1:]),
                    dict(keys=[dict(spec["keys"][0],tick=510),spec["keys"][1]])]:
            with self.assertRaises(ValueError):
                self.make(dict(spec,**bad))

    def test_permissions_and_revision(self):
        spec=dict(move="spiral",side="right",distance=[125,90],roll=[-1,2],fov=[68,54])
        b=self.make(spec,allow=["distance","fov"])
        v=sb.build(self.plan,{"shots":{"S02":{"action":"保留"}}},b)
        item=batch.prepare(self.plan,["T01"],None,board=v)[0]
        self.assertEqual(item["camera"]["options"],1)
        for name,value in spec.items():
            self.assertEqual(item["camera"]["selected"]["params"][name],value)
        self.assertEqual(item["job"]["keys"][-1]["roll"],2)
        self.assertEqual(item["job"]["keys"][0]["fov"],68)
        self.assertEqual(item["job"]["keys"][-1]["fov"],54)
        self.assertEqual(batch.prepare(self.plan,["T01"],None,board=v),[item])
        self.assertRaises(ValueError,batch.prepare,self.plan,None,None,[item["override"]],v)
        v["shots"][0]["camera"]["move"]="follow"
        self.assertRaises(ValueError,batch.prepare,self.plan,None,None,[],v)

    def test_reject(self):
        for spec in [dict(move="match"),dict(move="match",match_tick=499),dict(move="orbit",angle=[2,2]),
                     dict(move="push",distance=[60,100]),dict(move="low",height=[25,60]),dict(side="wrong"),
                     dict(move="bad"),dict(move="truck",fov=[48,float("nan")]),dict(move="low",extra=1)]:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                self.make(spec)
        with self.assertRaises(ValueError):
            self.make(dict(move="match",match_tick=521),direct_next=None)
        with self.assertRaises(ValueError):
            sb.build(self.plan,{"shots":{"S02":{"camera":{"move":"truck"}}}})
        self.s["point"]=None
        with self.assertRaises(ValueError):
            self.make(dict(move="two_shot"))

    def test_sampling_limit_and_death(self):
        self.s.update(out_tick=4100)
        rows=d.track(self.s,"7")
        cfg=cm.settings(self.s,dict(move="truck",side="left",sway=.4))
        keys=cm.trajectory(self.s,rows,cfg)
        self.assertLessEqual(len(keys),256)
        self.assertEqual(len({k["tick"] for k in keys}),len(keys))
        self.assertEqual(cm.filtered(rows,4099)[0],rows[-1]["xyz"])

    def test_errors_metric(self):
        self.assertGreater(cm.frame_error([0,0,0],[10,0,0],[-1,0,0],90,0),1)
        self.assertAlmostEqual(cm.frame_error([0,0,0],[10,0,0],[10,10,0],90,0),1)
        self.assertAlmostEqual(cm.frame_error([0,0,0],[10,0,0],[10,0,5.625],90,0),1)

    def test_optional_filter_and_offline(self):
        b=sb.build(self.plan,{"shots":{"S01":{"level":"optional"}}})
        with patch.object(batch.capture,"capture",side_effect=AssertionError("capture")):
            self.assertEqual([x["id"] for x in batch.prepare(self.plan,None,None,board=b)],["T02"])
            self.assertEqual(len(batch.prepare(self.plan,["S01"],None,board=b)),1)
            self.assertEqual(len(batch.prepare(self.plan,None,None)),2)


if __name__=="__main__":
    unittest.main()
