"""03-C. Synthetic review, camera risks, exception scoping and bounded evidence."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import archive
import prevention
import problem_library as pl
import problem_samples as samples
import problems
import setup_env as setup
import storyboard as sb
import technique_library as tl
import technique_match as tm
from test_camera_motion import fixture
from test_techniques import EMPTY,choices,plan,run


def ctx(p,*risks,**kwargs):
    return dict(plan_digest=sb.digest(p),risks=list(risks),**kwargs)


def risk(code,recipe="precision",**kwargs):
    return dict(dict(shot="S01",recipe=recipe,code=code,first=532,last=545,evidence="E2"),**kwargs)


def candidate(report,k):
    return next(c for e in report["events"] for c in e["candidates"] if c["id"]==k)


def shoulder():
    p=fixture()
    s,hit=p["shots"]
    s.update(priority="B",kind="shoulder",event_tick=548)
    p["takes"][0]["kind"]="shoulder"
    hit.update(event_tick=548,kill_ticks=[548],protect_cut=[540,563])
    p["kills"]=[dict(tick=548)]
    return p


class History(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.store=Path(work.name)
        self.book=pl.rules(tl.catalog())
        self.case=dict(id="sample",incident="angle",rule="CAM-001",recipes=["close"],level="E2",
                       work="old",map="test",symptom="s",condition="c",cause="p",fix="f",
                       result="r",source="feedback")

    def check(self,*cases,confirmed=None):
        doc=dict(schema=pl.SCHEMA,cases=list(cases),confirmed_rules=confirmed or {})
        doc["digest"]=sb.digest(doc)
        return pl.checked(doc,self.book,EMPTY)

    def test_private_optional_no_writes(self):
        info=problems.run(["list","--detail","--store",str(self.store)])
        self.assertEqual((info["groups"],info["cases"],info["media_bytes"]),(8,0,0))
        self.assertFalse(list(self.store.iterdir()))

    def test_dedupe_retries_and_no_automatic_promotion(self):
        self.check(self.case)
        with self.assertRaises(ValueError):
            self.check(self.case,dict(self.case,id="retake"))
        with self.assertRaises(ValueError):
            self.check(self.case,confirmed={"CAM-001":["sample","sample"]})
        with self.assertRaises(ValueError):
            self.check(dict(self.case,level="E3"))
        with self.assertRaises(ValueError):
            self.check(dict(self.case,rule="CAM-404"))

    def test_bad_digest_and_unverified_history(self):
        doc=self.check(dict(self.case,level="E1"))
        self.assertIsNone(pl.related(doc,"CAM-001","close","test"))
        doc["cases"][0]["symptom"]="changed"
        with self.assertRaisesRegex(ValueError,"摘要"):
            pl.checked(doc,self.book,EMPTY)

    def test_reference_range_uses_real_edit_frames(self):
        row=dict(self.case,level="E3",verified_by="user",reference=dict(master="v",range=[1,1],frames=[0,22]))
        doc=dict(schema=pl.SCHEMA,cases=[row])
        doc["digest"]=sb.digest(doc)
        index=dict(films={"old":dict(master="v",edits=[dict(frames=[0,22])])})
        pl.checked(doc,self.book,index)
        index["films"]["old"]["edits"][0]["frames"]=[0,21]
        with self.assertRaises(ValueError):
            pl.checked(doc,self.book,index)


class Prevention(unittest.TestCase):
    def test_suspicion_is_not_a_veto(self):
        p=plan()
        board,report=run(p,context=ctx(p,risk("SOUND-001",evidence="E1")))
        self.assertEqual(board,run(p)[0])
        self.assertEqual(candidate(report,"precision")["checks"][0]["decision"],"check")

    def test_confirmed_risk_uses_safe_alternate_preserves_all_hits(self):
        p=plan()
        board,report=run(p,context=ctx(p,risk("SOUND-001"),prefer=["precision"]))
        self.assertEqual(choices(report),["rapid"])
        self.assertEqual([t for s in board["shots"] for t in s["protection"]["ticks"]],[532,592,628])
        self.assertTrue(candidate(report,"precision")["review"])

    def test_repeated_aesthetic_warning_penalizes_once(self):
        p=plan()
        n=risk("PACE-002")
        both=ctx(p,n,dict(n,first=542))
        for pref in ([],["precision"]):
            item=candidate(run(p,context=dict(both,prefer=pref))[1],"precision")
            if pref:
                self.assertNotIn("unadjusted",item)
            else:
                self.assertAlmostEqual(item["unadjusted"]-item["score"],8)
        self.assertEqual(choices(run(p,context=ctx(p,risk("LOOK-002")))[1]),["precision"])

    def test_authored_not_replaced(self):
        p=plan()
        board,_=run(p)
        more,r=run(p,previous=board,context=ctx(p,risk("SOUND-001")))
        self.assertEqual(more,board)
        self.assertTrue(r["authored"])
        self.assertTrue(candidate(r,"precision")["review"])

    def test_no_forged_critical_error_or_stale_plan(self):
        p=plan()
        for notes in (ctx(p,risk("EDIT-001")),ctx(p,risk("PACE-002",first=0)),
                      ctx(p,risk("CAM-002")),ctx(p,risk("SOUND-001",evidence="E4")),
                      ctx(p,risk("PACE-002",shot="S99")),dict(risks=[risk("PACE-002")])):
            with self.assertRaises(ValueError):
                run(p,context=notes)
        board,_=run(p)
        board["shots"][0]["protection"]["ticks"]=[]
        with self.assertRaisesRegex(ValueError,"EDIT-001"):
            list(prevention.verify_action(p,board,[]))

    def test_ground_exception_never_masks_another_issue(self):
        p=plan((532,))
        p["events"]=[dict(kind="player_death",tick=552,actor=dict(id="7"))]
        ground=risk("CAM-003","rollcut",first=564,last=580)
        occlusion=dict(ground,code="CAM-002")
        ex=dict(shot="S01",first=564,last=580,intent="planned_ground")
        _,r=run(p,context=ctx(p,ground,occlusion,exceptions=[ex]))
        a=candidate(r,"rollcut")
        self.assertEqual([c["decision"] for c in a["checks"]],["planned","review"])
        self.assertTrue(a["review"])
        for invalid in (dict(ex,shot="S02"),dict(ex,last=581),dict(ex,first=550),dict(ex,intent="anything")):
            with self.assertRaises(ValueError):
                run(p,context=ctx(p,ground,exceptions=[invalid]))
        with self.assertRaisesRegex(ValueError,"阵亡"):
            run(p,context=ctx(p,dict(ground,first=550),exceptions=[dict(ex,first=550)]))

    def test_other_side_still_requires_preflight(self):
        p=shoulder()
        n=risk("CAM-001","close",side="left")
        board,r=run(p,context=ctx(p,n))
        self.assertEqual(r["events"][0]["camera"]["side"],"right")
        self.assertIn("无导航数据",r["events"][0]["camera"]["warnings"])
        self.assertEqual(r["active"],["S02"])
        self.assertEqual(board,run(p)[0])
        _,r=run(p,context=ctx(p,n,dict(n,side="right")))
        self.assertTrue(candidate(r,"close")["review"])
        self.assertNotIn("camera",r["events"][0])


def evidence():
    p=plan((532,))
    p["takes"][0].update(start_tick=432,end_tick=623)
    p["player"]["name"]="example"
    board,_=run(p,"A")
    name="T01-CINE"+"a"*12
    clip=dict(shot="S01",index=1,first=0,count=720,mask="archive",source=name,fps=240,queue=[],events=[])
    ident=dict(sha256=p["sha256"],storyboard=board["digest"],round=p["round"])
    r=dict(ident,schema="cs2-review/1",clips=[clip])
    m=dict(ident,schema="cs2-motion/2",clips=[dict(clip,mask_mode="archive",kind="pov",origin=432)])
    n=dict(schema="cs2-observations/1",review_digest=sb.digest(r),observations=[
        dict(index=1,first=331,last=370,issue="wall",source=name,evidence="confirmed obstruction")])
    return p,board,r,m,n


class Samples(unittest.TestCase):
    def test_only_confirmed_review_eligible(self):
        p,b,r,m,n=evidence()
        self.assertFalse(samples.review_cases(p,b,r,m)["confirmed"])
        n["observations"][0]["issue"]="normal"
        self.assertEqual(samples.review_cases(p,b,r,m,n)["normal"],1)
        n["observations"][0]["issue"]="wrong_player"
        self.assertEqual(samples.review_cases(p,b,r,m,n)["confirmed"][0]["kind"],"text")
        bad=deepcopy(m)
        bad["clips"][0]["source"]="other"
        with self.assertRaises(ValueError):
            samples.review_cases(p,b,r,bad,n)
        n["review_digest"]="incorrect"
        with self.assertRaises(ValueError):
            samples.review_cases(p,b,r,m,n)

    def test_window_and_retry_identity(self):
        p,b,r,m,n=evidence()
        first=samples.review_cases(p,b,r,m,n)["confirmed"][0]
        self.assertEqual(samples.window(first,720),(350,1))
        for x in (r["clips"][0],m["clips"][0],n["observations"][0]):
            x["source"]="T01-CINE"+"b"*12
        n["review_digest"]=sb.digest(r)
        new=samples.review_cases(p,b,r,m,n)["confirmed"][0]
        self.assertEqual(first["key"],new["key"])
        self.assertNotEqual(first["selection"],new["selection"])
        self.assertEqual(samples.window(dict(first,kind="clip"),720),(0,720))
        with self.assertRaises(ValueError):
            samples.window(dict(first,kind="clip",last=1700),2000)

    @unittest.skipUnless(os.environ.get("CS2_CINEMATIC_TEST_MEDIA"),"requires local FFmpeg")
    def test_real_ffmpeg_review_and_budget(self):
        media=Path(os.environ["CS2_CINEMATIC_TEST_MEDIA"])
        p,b,r,m,n=evidence()
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root=Path(work.name)/"code"
        root.mkdir()
        local=setup.owned(root,True)
        store=root.parent/"private"
        folder=local/"takes"/r["clips"][0]["source"]
        raw=folder/"raw"/"take0000"
        raw.mkdir(parents=True)
        def save(path,obj):
            path.write_text(json.dumps(obj),encoding="utf8")
        save(local/"paths.json",dict(ffmpeg_bin=str(media)))
        save(folder/"capture.json",dict(sha256=p["sha256"],selection="T01",usable_source_frames=720,
            config=dict(exact=True,restored=True,launch_match=True,pending=False),
            source=dict(size=[1920,1080],fps=240,frames=720),
            job=dict(rate=64,fps=240,keys=[],steam="7",name="example",begin=432,end=624),
            events=["LOADED","SEEK","POV","START 432","STOP 624","EXIT"]))
        cmd=[media/"ffmpeg.exe","-nostdin","-v","error","-f","lavfi","-i"]
        subprocess.run(cmd+["color=blue:s=1920x1080:r=240:d=3","-c:v","libx264","-preset","ultrafast",
                            "-threads","3",raw/"video.mp4"],check=True,timeout=60)
        subprocess.run(cmd+["sine=d=3:r=48000",raw/"audio.wav"],check=True,timeout=30)
        save(root/"plan.json",p)
        save(root/"storyboard.json",b)
        save(root/"review.json",r)
        save(root/"motion.json",m)
        before=archive.digest(raw/"video.mp4")
        with patch.object(setup,"ROOT",root):
            args=["review",str(root/"plan.json"),"--storyboard",str(root/"storyboard.json"),
                  "--review",str(root/"review.json"),"--observations",str(root/"notes.json"),
                  "--store",str(store)]
            for issue,filename in (("wall","example.png"),("audio","example.mp4")):
                n["observations"][0]["issue"]=issue
                save(root/"notes.json",n)
                item=problems.run(args)["confirmed"][0]
                use=args+["--keep",item["selection"]]
                if issue=="wall":
                    with patch.object(pl,"LIMIT",1),self.assertRaisesRegex(ValueError,"预算"):
                        problems.run(use)
                result=problems.run(use)
                self.assertEqual(result["status"],"saved")
                self.assertTrue((Path(result["folder"])/filename).is_file())
                self.assertEqual(problems.run(use)["status"],"existing")
        self.assertEqual(before,archive.digest(raw/"video.mp4"))
