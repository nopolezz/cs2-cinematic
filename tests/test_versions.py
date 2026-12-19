"""Offline A/B contracts. No game or recording environment."""
from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import compare_versions as cv
import version_pairs as vp
import version_score as vs
import version_view as view
import source_qc
from test_source_qc import fixture


def clip():
    return dict(shot="S01",source="take1",origin=100,first=0,count=240,lo=100,hi=164,fps=240,
                kind="finish",n=120,a=0,b=120,edges=list(range(0,241,2)),moments={"132":60},hits=[132],
                rhythm=dict(events=[["fire",101],["fire",164]]))


def evidence(m=None,kind="finish"):
    return dict(qc=source_qc.evaluate(m or fixture(),0,240,kind),camera="match",camera_note="",
        first=0,count=240,fps=240,events=[],motion=dict(continuous=119),id="A",protected=["head"],
        coverage=dict(head=dict(sample=60)),framing=dict(total=240,inside=240))


def assess(a,b):
    events=[dict(reference=120,raw=120)]
    return vs.assess(vs.measure(a,events,0),vs.measure(b,events,1))


class VersionClock(unittest.TestCase):
    def mapping(self,c=None,**kw):
        p=dict(origin=100,fps=240,usable=240)
        p.update(kw)
        return vp.map_time(c or clip(),p,dict(event_tick=132))

    def test_exact(self):
        c=clip()
        old=deepcopy(c)
        m=self.mapping(c)
        self.assertEqual(c,old)
        self.assertEqual([e["tick"] for e in m["events"]],[101,132])
        self.assertEqual(m["events"][-1]["output"],60)
        self.assertEqual(m["max_center_ms"],0)
        self.assertEqual(len(m["frames"]),120)

    def test_tick_offset(self):
        m=self.mapping(origin=99,usable=244)
        self.assertEqual((m["first"],m["count"]),(4,240))
        self.assertEqual(m["events"][-1]["raw"],123)
        self.assertLessEqual(abs(m["edge_ms"][0]),500/240)

    def test_mixed_fps(self):
        m=self.mapping(fps=480,usable=480)
        self.assertEqual(m["events"][-1]["raw"],240)
        self.assertEqual(m["frames"][60],[60,121,242])

    def test_nonlinear(self):
        c=clip()
        c["edges"]=list(range(81))+list(range(84,241,4))
        self.assertEqual(self.mapping(c)["events"][-1]["output"],90)

    def test_missing_head_or_tail(self):
        for kw in (dict(origin=101),dict(usable=239),dict(fps=60)):
            with self.assertRaises(ValueError):
                self.mapping(**kw)

    def test_insufficient_slow_motion(self):
        c=dict(clip(),fps=480,hi=132,edges=list(range(101))+list(range(107,241,7)))
        with self.assertRaisesRegex(ValueError,"变速"):
            self.mapping(c)

    def test_rounded_out_event(self):
        c=clip()
        c["hits"]=[100]
        with self.assertRaisesRegex(ValueError,"关键事件"):
            self.mapping(c,origin=99,usable=244)

    @patch("version_pairs.storyboard.check")
    def test_mixed_inputs(self,_):
        c=clip()
        p=dict(round=3,sha256="demo",kills=[dict(tick=132)],tick_rate=64)
        board=dict(digest="d",stage="review",shots=[dict(id="S01",level="required")])
        t=dict(schema="cs2-edit/1",round=3,sha256="demo",storyboard=dict(digest="d"),fps=120,
               clips=[c],frames=120,kills={"132":60})
        r=dict(schema="cs2-repair-plan/1",round=3,sha256="demo",storyboard="d",offline_only=True,
               record_authorized=False,applied=False,clips=[dict(c,index=1)])
        vp.validate(p,board,t,r)
        for patch_ in (dict(round=4),dict(sha256="wrong"),dict(fps=60),dict(kills={}),
                       dict(clips=[dict(c,source="other")]),dict(storyboard=dict(digest="other"))):
            with self.assertRaises(ValueError):
                vp.validate(p,board,dict(t,**patch_),r)

    def test_no_execute_flags(self):
        with redirect_stderr(StringIO()):
            for op in ("--record","--render","--apply","--launch"):
                with self.assertRaises(SystemExit):
                    cv.parse(["plan","--timeline","t","--storyboard","b","--repair","r",op])


class Technical(unittest.TestCase):
    def test_faults(self):
        for key,code in (("dark","black"),("panel","panel"),("mad","freeze")):
            m=fixture()
            m["video"][key][:200]=0 if key=="mad" else 1
            r=assess(evidence(),evidence(m))
            self.assertEqual(r["status"],"block_b")
            self.assertIn(code,r["results"][1]["blocked"])
            self.assertIsNone(r["index"])

    def test_flash_and_pan(self):
        m=fixture()
        m["video"]["bright"][:100]=1
        v=evidence(m,"flash_low")
        v["events"]=[dict(start=10,last=60,level="context",kind="motion",reasons=["turn"])]
        self.assertEqual(assess(evidence(),v)["status"],"flat")

    def test_camera_over_scores(self):
        a,b=evidence(),evidence()
        a["framing"]=dict(total=240,outside=240)
        b["camera"]="error"
        self.assertEqual(assess(a,b)["status"],"block_b")
        self.assertEqual(assess(b,a)["status"],"block_a")
        self.assertEqual(assess(b,b)["status"],"block_both")

    def test_audio(self):
        m=fixture()
        m["audio"]["peak"][:]=0
        self.assertEqual(assess(evidence(),evidence(m))["status"],"block_b")

    def test_unsupported(self):
        a,b=evidence(),evidence()
        b.update(coverage={},framing={},motion={})
        r=assess(a,b)
        self.assertEqual(r["status"],"limited")
        self.assertNotIn("subject",r["delta"])
        self.assertIsNone(r["index"])

    def test_no_double_count(self):
        b=evidence()
        b["events"]=[dict(level="review",kind="local",start=90,last=149,reasons=["local_change"])]*2
        r=assess(evidence(),b)
        self.assertEqual(r["delta"]["motion"],25)
        self.assertEqual(r["delta"]["event"],100)
        self.assertEqual(r["status"],"risk_b")
        self.assertEqual(assess(b,evidence())["status"],"risk_a")

    def test_ambiguous_geometry(self):
        b=evidence()
        b["events"]=[dict(level="priority",kind="geometry",start=27,last=35,reasons=["near_clip"])]
        self.assertEqual(assess(evidence(),b)["status"],"review")

    def test_context_unchanged(self):
        v=evidence()
        prior=deepcopy(v)
        result=assess(v,v)
        self.assertEqual(prior,v)
        self.assertEqual(result["common_weight"],90)
        self.assertNotIn("transition",result["delta"])

    def test_empty_and_stale(self):
        r=dict(schema="cs2-versions/1",pairs=[],inventory=[],round=3,offline_only=True,output_fps=120,
               record_authorized=False,applied=False,skipped=[])
        result=vs.compare(r)
        self.assertIn("0 组对比",view.page(r,result))
        with self.assertRaises(ValueError):
            view.page(dict(r,round=4),result)
