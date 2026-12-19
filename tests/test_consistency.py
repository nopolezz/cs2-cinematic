"""Offline conformance checks. No game processes, actual recordings or user settings."""
from copy import deepcopy
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from test_camera_motion import fixture
import batch
import consistency as cc
import consistency_view as view
import edit
import storyboard as sb


class ReusedSources(unittest.TestCase):
    """A previous-version camera, a shortened personal POV and a current camera."""
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.local=Path(tmp.name)
        p=self.plan=fixture()
        p["shots"].append(dict(p["shots"][0],id="S03",source="T03"))
        p["takes"].append(dict(p["takes"][0],id="T03",shots=["S03"]))
        p["player"]["id"]="76561198000000001"
        for item in p["shots"]+p["takes"]:
            item["target"]=p["player"]["id"]
        for s in p["shots"]:
            s["tracks"][0]["id"]=s["target"]
        old=sb.build(p)
        b=self.board=sb.build(p,previous=old)
        jobs=batch.prepare(p,["S01","S02","S03"],None,board=b)
        jobs[1].update(id="T02")  # old recording covers the cut but not the whole take
        clips=[]
        for i,j in enumerate(jobs):
            d=self.local/"takes"/(j["id"]+"-CINE"+"a"*12)
            raw=d/"raw"/"take0000"
            raw.mkdir(parents=True)
            for file in (raw/"audio.wav",raw/"video.mp4",d/"preview.mp4"):
                file.write_bytes(b"evidence")
            rec=dict(selection=j["id"],sha256=p["sha256"],job=j["job"],
                     config=dict(exact=True,restored=True,launch_match=True,pending=False),
                     events=["LOADED","SEEK 200"]+(["POV 209"] if i==1 else ["CAM 200","VIEW"])
                            +["START 500","STOP 565 244","EXIT"],
                     source=dict(frames=244,fps=240,size=[1920,1080]),usable_source_frames=244,
                     preview=dict(fps=120,frames=122))
            (d/"capture.json").write_text(json.dumps(rec),encoding="utf8")
            if i!=1:
                j.update(state="done",result=batch.verify_result(d,j,p["sha256"]))
            clips.append(dict(shot=j["shots"][0],kind=p["shots"][i]["kind"],legacy=i==1,
                              path=str(raw),source="raw" if i==1 else d.name,origin=500,fps=240,
                              first=0,count=180,lo=500,hi=548,post={},hits=[],a=90*i,b=90*(i+1),
                              n=90,edges=list(range(0,181,2))))
        def report(board,entry):
            return dict(schema="cs2-batch/1",sha256=p["sha256"],round=1,jobs=[entry],live=True,
                        storyboard=dict(version=board["version"],digest=board["digest"]),
                        signature=sb.digest([batch.signature(p,[entry]),board["digest"]]))
        self.archived=report(old,jobs[0])
        self.file=self.local/"batches"/("a"*16)/"batch.json"
        self.file.parent.mkdir(parents=True)
        self.file.write_text(json.dumps(self.archived),encoding="utf8")
        self.current=report(b,jobs[2])
        self.tl=dict(clips=clips,storyboard=dict(digest=b["digest"]),sha256=p["sha256"],round=1,
                     frames=270,overlays=[dict(kind="card",text="ID",start=0)],kills={},fps=120,
                     rhythm=dict(audio="native-pcm"),finish="opencl-1",quality_profile="cinematic-v3")

    def check(self):
        with patch.object(cc,"probe_unbatched"):
            return cc.preflight(self.plan,self.board,self.tl,self.local,self.current)

    def test_mixed_sources_and_strict_current_version(self):
        r=self.check()
        self.assertEqual(cc.status(r),"pass",r["issues"])
        self.assertEqual([s["sources"][0]["kind"] for s in r["shots"]],
                         ["historical","library","specified"])
        self.assertIn("历史批次 "+"a"*16+" · V1",view.page(r))
        self.assertIn("旧库本地原片",view.page(r))
        self.assertIn("指定批次 · V2",view.page(r))
        self.current=self.archived
        with self.assertRaises(ValueError):
            self.check()

    def test_mismatch_cannot_fall_back_to_another_batch(self):
        self.archived["signature"]="wrong"
        self.file.write_text(json.dumps(self.archived),encoding="utf8")
        self.current["jobs"][0]["result"]["folder"]="S03-CINE"+"b"*12
        r=self.check()
        self.assertEqual({v["shot"] for v in r["issues"]},{"S01","S03"})
        self.assertEqual(cc.status(r),"error")

    def test_actual_file_tamper_or_missing_audio(self):
        first,second,_=self.tl["clips"]
        (Path(first["path"])/"video.mp4").write_bytes(b"different")
        (Path(second["path"])/"audio.wav").unlink()
        r=self.check()
        self.assertEqual({v["shot"] for v in r["issues"]},{"S01","S02"})
        self.assertEqual(cc.status(r),"error")

    def test_library_requires_local_identity_window_and_trace(self):
        c=self.tl["clips"][1]
        file=Path(c["path"]).parents[1]/"capture.json"
        rec=sb.read(file)
        for k,v in [("steam","0"),("begin",480),("fps",480),("keys",[{}])]:
            with self.subTest(k=k):
                file.write_text(json.dumps(dict(rec,job=dict(rec["job"],**{k:v}))),encoding="utf8")
                self.assertEqual(cc.status(self.check()),"error")
        file.write_text(json.dumps(dict(rec,sha256="b"*64)),encoding="utf8")
        self.assertEqual(cc.status(self.check()),"error")
        file.write_text(json.dumps(rec),encoding="utf8")
        c["origin"]+=1
        self.assertEqual(cc.status(self.check()),"error")
        c["origin"]-=1
        file.unlink()
        self.assertEqual(cc.status(self.check()),"review")
        c["path"]=str(self.local/"external"/"T02-CINEaaaaaaaaaaaa"/"raw"/"take0000")
        self.assertEqual(cc.status(self.check()),"review")


class Conformance(unittest.TestCase):
    def setUp(self):
        self.plan=fixture()
        self.board=sb.build(self.plan)
        self.jobs=batch.prepare(self.plan,None,None,board=self.board)
        self.selected=self.jobs[0]
        self.rec=dict(selection=self.selected["id"],sha256=self.plan["sha256"],job=self.selected["job"])
        self.r=dict(issues=[])

    def camera(self,rec,selected=None):
        return cc.camera_status(self.plan,self.plan["shots"][0],self.board["shots"][0],rec,selected)[0]

    def test_missing_camera_is_not_certified(self):
        self.assertEqual(self.camera(None),"unknown")
        self.assertEqual(self.camera(self.rec),"match")
        self.assertEqual(self.camera(self.rec,self.selected),"match")
        changed=deepcopy(self.rec)
        changed["job"]["keys"][0]["xyz"][1]+=5
        self.assertEqual(self.camera(changed),"different")
        self.assertEqual(self.camera(changed,self.selected),"error")

    def test_pov_must_match_player(self):
        s=self.plan["shots"][1]
        rec=dict(selection=self.jobs[1]["id"],sha256=self.plan["sha256"],job=self.jobs[1]["job"])
        def check():
            return cc.camera_status(self.plan,s,self.board["shots"][1],rec)[0]
        rec["job"]["steam"]=self.plan["player"]["id"]
        self.assertEqual(check(),"match")
        rec["job"]["steam"]="wrong"
        self.assertEqual(check(),"error")
        rec["job"].pop("steam")
        self.assertEqual(check(),"unknown")

    def test_batch_provenance(self):
        b=self.board
        report=dict(schema="cs2-batch/1",jobs=self.jobs,sha256=b["sha256"],round=b["round"],
                    storyboard=dict(version=b["version"],digest=b["digest"]),
                    signature=sb.digest([batch.signature(self.plan,self.jobs),b["digest"]]))
        self.assertIn("S01",cc.chosen_jobs(self.plan,b,report))
        with self.assertRaises(ValueError):
            cc.chosen_jobs(self.plan,sb.build(self.plan,previous=b),report)
        self.jobs[0]["job"]["keys"][0]["roll"]=1
        with self.assertRaises(ValueError):
            cc.chosen_jobs(self.plan,b,report)

    def test_clip_fields_and_graphics(self):
        ref=dict(storyboard=dict(digest="a"),clips=[dict(shot="S01",a=0,b=3,n=3,
                 edges=[0,2,4,6],focus=dict(push=.02),post=dict(shutter=270))],
                 overlays=[dict(start=0,n=2)],kills={531:2})
        saved=cc.normalized(ref)
        cc.compare_timeline(self.r,ref,saved)
        self.assertEqual(cc.status(self.r),"pass")
        saved["clips"][0].update(shot="S02",b=4,edges=[],focus={},post={})
        saved.update(overlays=[],kills={})
        cc.compare_timeline(self.r,ref,saved)
        self.assertEqual({x["area"] for x in self.r["issues"]},{"分镜","切点","节奏","精修","后期","包装","击杀"})

    def test_archival_defaults(self):
        old=dict(clips=[dict(shot="S01")])
        v=dict(clips=[dict(shot="S01",post=dict(motion=1,shutter=270))])
        cc.compare_timeline(self.r,v,old)
        self.assertEqual(cc.status(self.r),"review")
        v["clips"][0]["post"]["gain_db"]=-5
        cc.compare_timeline(self.r,v,old)
        self.assertEqual(cc.status(self.r),"error")

    def test_missing_evidence_and_unknown_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            cc.delivery(self.r,{},Path(tmp),None,None)
            self.assertEqual(cc.status(self.r),"error")
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_media_is_not_a_binary_claim(self):
        m=dict(pictures=[dict(similarity=.1,shot="S01",frame=5)],sync_equal=True,
               audio=dict(score=.9,fire=[dict(tick=129,score=.5)]))
        cc.assess_media(self.r,m)
        self.assertEqual(cc.status(self.r),"review")
        m["sync_equal"]=False
        cc.assess_media(self.r,m)
        self.assertEqual(cc.status(self.r),"error")

    def test_shifted_sound_and_different_images(self):
        try:
            import numpy as np
            import media_check as mc
        except ImportError:
            self.skipTest("NumPy")
        x=np.random.default_rng(12).normal(size=(48000,2))
        self.assertEqual(mc.pcm_match(x,x),1)
        self.assertLess(mc.pcm_match(x,np.roll(x,400,axis=0)),.8)
        self.assertIsNone(mc.pcm_match(x*0,x*0))
        y=x[:72*128,0].reshape(72,128)
        self.assertEqual(mc.similarity(y,y,["card"]),1)
        self.assertLess(mc.similarity(y,np.flip(y),[]),.7)

    def test_audio_pts_and_stereo(self):
        import media_check as mc
        video=dict(codec_type="video",start_time="0.0")
        sound=dict(codec_type="audio",start_time="0.001",channels=2)
        self.assertEqual(mc.track_offset([video,sound]),1.)
        for row in [dict(sound,start_time="0.009"),dict(sound,start_time="-0.09"),dict(sound,channels=1)]:
            with self.assertRaises(ValueError):
                mc.track_offset([video,row])

    def test_delivery_binding(self):
        import media_check
        actual=dict(storyboard=dict(digest="ok"),clips=[],rhythm=dict(motion_frames=0))
        ev=dict(sha256="m",audio=dict(score=1,fire=[]),pictures=[])
        qc=dict(cfr=120,size=[1920,1080],audio_rate=48000,decode="pass",clips=0,
                rhythm=dict(motion_frames=0,rendered_motion_frames=0),
                binding=dict(storyboard="ok",timeline=sb.digest(actual),movie="m"))
        for key in [None,"movie","timeline","storyboard"]:
            q=deepcopy(qc)
            if key:
                q["binding"][key]="invalid"
            r=dict(issues=[],digest="ok")
            with patch("storyboard.read",side_effect=[actual,q,{}]),patch.object(media_check,"inspect_media",return_value=(ev,{})):
                cc.delivery(r,actual,Path("."),None,None)
            self.assertEqual(cc.status(r),"error" if key else "pass")

    def test_command_scope_and_html(self):
        with redirect_stderr(StringIO()):
            for args in (["--audit","folder"],["--batch-report","file"],
                         ["--storyboard","v","--render","--audit","out"]):
                with self.assertRaises(SystemExit):
                    edit.parse_args(["plan",*args])
        r=dict(phase="timeline",issues=[],round=1,version=2,digest="a"*64,segments=1,
               frames=100,kills=0,overlays=0,shots=[dict(id="S01",action="<img>",start=0,
               end=100,camera="unknown",detail="<test>")])
        self.assertNotIn("<img>",view.page(r))
