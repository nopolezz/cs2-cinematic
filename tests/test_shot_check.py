"""03-3-C/D regression tests, without the recording backend."""
from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import shot_check as cli
import shot_sanity as guard
import edit
from test_versions import clip


class ShotCheck(unittest.TestCase):
    def setUp(self):
        self.a=dict(clip(),legacy=True)
        self.b=dict(clip(),legacy=True,shot="S02",kind="pov",source="other",a=120,b=240,
                    events=[],hits=[],moments={},lo=164,hi=228,origin=164)
        self.choices=[dict(id=c["shot"],kind=c["kind"],target="p",level="required",
                           event_tick=c["lo"]+32,protection=None) for c in [self.a,self.b]]
        self.choices[0]["protection"]=dict(ticks=[132],interval=[124,148])
        self.plan=dict(sha256="h",round=4,tick_rate=64,kills=[dict(tick=132)],shots=self.choices)
        self.board=dict(shots=self.choices,digest="d")
        self.tl=dict(schema="cs2-edit/1",round=4,sha256="h",fps=120,storyboard=dict(digest="d"),
                     clips=[self.a,self.b],frames=240,kills={"132":60})

    def result(self):
        with patch("shot_sanity.storyboard.check"):
            return guard.build(self.plan,self.board,self.tl,None)

    def test_clear_normal_cut(self):
        saved=deepcopy(self.tl)
        r=self.result()
        self.assertEqual(r["status"],"clear")
        self.assertEqual(len(r["cuts"]),1)
        self.assertEqual(self.tl,saved)
        self.assertFalse(r["applied"] or r["record_authorized"])
        self.assertIn("未附运动复核",cli.page(r))

    def test_wrong_player(self):
        self.board=deepcopy(self.board)
        self.board["shots"][1]["target"]="wrong"
        self.assertEqual(self.result()["status"],"error")

    def test_missing_kill_and_wrong_owner(self):
        self.a.update(hits=[],moments={})
        self.assertEqual({e["code"] for e in self.result()["issues"]},{"owner","timeline"})

    def test_protection(self):
        self.choices[0]["protection"]["interval"]=[94,150]
        self.assertIn("trim",[e["code"] for e in self.result()["issues"]])

    def test_gap_or_duplicate_frame(self):
        for pos in [119,121]:
            self.b["a"]=pos
            r=self.result()
            self.assertEqual(r["status"],"error")
            self.assertFalse(r["cuts"])

    def test_malformed_edges(self):
        self.b["edges"]=[]
        self.assertEqual(self.result()["status"],"error")

    def test_direct_next(self):
        self.choices[0]["direct_next"]="S03"
        self.assertEqual(self.result()["status"],"error")

    def test_ordinary_rewind_in_insert(self):
        self.b.update(lo=120,hi=184,origin=120)
        r=self.result()
        self.assertEqual(r["status"],"clear")
        self.assertEqual(r["issues"][0]["level"],"info")

    def test_continuous_shooting(self):
        for shift,code in ((-3,"rewind"),(4,"skip")):
            _,flags=guard.join(dict(self.a,kind="runner"),dict(self.b,lo=164+shift),dict(direct_next="S02"))
            self.assertEqual(flags[0][:2],("review",code))

    def test_fast_cut_and_rounding(self):
        a=dict(self.a,kind="runner")
        self.assertFalse(guard.join(a,dict(self.b,lo=163.9),{})[1])
        b=dict(self.b,edges=[0,8])
        self.assertEqual(guard.join(a,b,{})[1][0][1],"speed")

    def test_flash_and_actor(self):
        flags=[]
        events=[dict(level="context",reasons=[k],start=0,last=90) for k in ("flash","actor","turn","weapon")]
        guard.visual(dict(issues=[dict(code="white",severity="context")]),dict(events=events),self.a,
                     lambda *args:flags.append(args))
        self.assertFalse(flags)

    def test_ambiguous_vs_hard(self):
        flags=[]
        q=dict(issues=[dict(code="black",severity="error",start=25)])
        r=dict(events=[dict(level="priority",start=47,last=56,reasons=["break"])])
        guard.visual(q,r,self.a,lambda *args:flags.append(args))
        self.assertEqual([a[0] for a in flags],["error","review"])

    def test_offscreen_only_when_sustained(self):
        with patch("shot_sanity.projection.tracks",return_value={}),patch("shot_sanity.projection.project") as project:
            project.return_value=dict(target=dict(state="offscreen"))
            self.assertEqual(guard.outside_run(self.a,{},[]),0)
            self.assertIsNone(guard.outside_run(dict(self.a,count=80),{},[]))
            for state in ("partial","inside","outside_track"):
                project.return_value=dict(target=dict(state=state))
                self.assertIsNone(guard.outside_run(self.a,{},[]))

    def test_unrelated_reports_rejected(self):
        with self.assertRaises(ValueError):
            guard.check_sources(self.tl,dict(schema="cs2-source-qc/1",sha256="other"))
        with self.assertRaises(ValueError):
            guard.check_motion(self.tl,dict(schema="cs2-review/1"),None)

    def test_review_routing(self):
        args=["p","--storyboard","b","--motion-review","review.json"]
        for mode in ([],["--render"],["--check-sources"]):
            self.assertEqual(edit.parse_args(args+mode).motion_review,Path("review.json"))
        for mode in ("--check-motion","--check-clearance","--check-occlusion","--projection","--proof"):
            with redirect_stderr(StringIO()),self.assertRaises(SystemExit):
                edit.parse_args(args+[mode])
        with redirect_stderr(StringIO()),self.assertRaises(SystemExit):
            edit.parse_args(["p","--motion-review","review.json"])

    def test_moved_cut_invalidates_motion_evidence(self):
        meta=dict(round=4,sha256="h",storyboard="d")
        parts=[dict(c,index=i,mask_mode="archive",mask="archive",events=[])
               for i,c in enumerate(self.tl["clips"],1)]
        review=dict(meta,schema="cs2-review/1",clips=parts)
        motion=dict(meta,schema="cs2-motion/2",clips=deepcopy(parts))
        self.assertEqual(guard.check_motion(self.tl,review,motion),parts)
        motion["clips"][1]["a"]+=1
        with self.assertRaisesRegex(ValueError,"切点"):
            guard.check_motion(self.tl,review,motion)

    def test_preflight_error_cannot_show_clear(self):
        with tempfile.TemporaryDirectory() as td,patch("shot_sanity.storyboard.check"):
            dest=Path(td)
            for state,code in [("pass",0),("review",0),("error",2)]:
                self.assertEqual(cli.write(dest,None,self.plan,self.board,self.tl,conformance=state),code)
                record=edit.read(dest/"shot-check.json")
                self.assertEqual(record["status"],"clear" if state=="pass" else state)
                self.assertEqual(record["preflight"],state)

    def test_no_launch_or_record_parameters(self):
        with redirect_stderr(StringIO()):
            for arg in ("--render","--record","--apply","--launch"):
                with self.assertRaises(SystemExit):
                    cli.main(["p","--storyboard","b","--timeline","t",arg])
