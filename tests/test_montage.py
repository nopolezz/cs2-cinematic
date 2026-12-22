"""Montage regression tests. All recordings are temporary synthetic fixtures."""
import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest
import numpy as np

import test_movie as fixtures
import test_production
import test_techniques
import handoff
import movie_render as out
import movie_timeline as timeline
import music_plan
import native_audio
import production
import source_metrics
import style_notes
import technique_library as library


class Montage(unittest.TestCase):
    def test_multiple_anchors_and_protected_actions(self):
        r=fixtures.combine(dict(anchors=[dict(event="P01/64",ms=1050),dict(event="P02/64",ms=2975)]))
        self.assertEqual(r["kills"],{"P01/64":126,"P02/64":357})
        self.assertEqual(r["frames"],480)
        for c in r["clips"]:
            self.assertEqual(c["n"],240)
            self.assertEqual(c["edges"][c["moments"]["64"]],480)
            samples,log=native_audio.group_track(np.ones((96000,2),np.float32),[c])
            self.assertEqual(log["events"][0]["error_ms"],0)
        for target in (1120,7777):
            with self.assertRaises(ValueError):
                fixtures.combine(dict(anchors=[dict(event="P01/64",ms=target)]))
        a=fixtures.section("a")
        a["clips"][0]["post"]["flight"]={}
        with self.assertRaises(ValueError):
            timeline.compose({"P01":a},{"anchors":[dict(event="P01/64",ms=1050)]},"song")

    def test_continuity_remains_a_review_not_a_veto(self):
        a,b=fixtures.section("a"),fixtures.section("b")
        c=b["clips"][0]
        c.update(n=130,b=130,edges=np.linspace(0,960,131).tolist(),moments={"64":65})
        b.update(frames=130,kills={64:65})
        r=timeline.compose({"P01":a,"P02":b},{})
        self.assertIn("long_fast_pov",[item["reason"] for item in r["review"]])
        self.assertIn("confirm_action_match",[item["reason"] for item in r["review"]])
        self.assertEqual(len(r["kills"]),2)

    def test_choose_and_cue(self):
        x=np.zeros(12000*8,np.float32)
        for k in range(1200,len(x),6000):
            x[k:k+60]=1
        cues=music_plan.analyse(x)
        self.assertIn(cues["pulse_bpm"],(60.,120.))
        self.assertTrue(any(abs(ms-1100)<=20 for ms,w in cues["peaks"]))
        trial=music_plan.suggest(cues,fixtures.combine(),{})
        self.assertTrue(trial["advice_only"])
        self.assertEqual(fixtures.combine(trial["recipe"])["frames"],480)
        scenes=[dict(id="a",priority=5,frames=120,keep=True),dict(id="b",priority=5,frames=180),
                dict(id="c",priority=9,frames=140)]
        self.assertEqual(music_plan.select(scenes,300)["selected"],["a","c"])
        with self.assertRaises(ValueError):
            music_plan.select(scenes,119)

    def test_boundaries_and_reprise(self):
        r=fixtures.combine(dict(phrases=[dict(at_ms=2000,source_ms=100,fade_ms=100)]))
        self.assertEqual(r["mix"]["phrases"],[dict(at=96000,source=4800,overlap=4800)])
        for p in ([dict(at_ms=3900,source_ms=0,fade_ms=200)],
                  [dict(at_ms=2000,source_ms=100,fade_ms=100)]*2):
            with self.assertRaises(ValueError):
                fixtures.combine(dict(phrases=p))
        with self.assertRaises(ValueError):
            fixtures.combine(dict(joins={"P01/S01":dict(method="fpv",scale=1,dx=10,dy=0,frames=10)}))
        a=fixtures.section("a")
        a["clips"][0]["rhythm"]["guards"].append([94000,96000])
        with self.assertRaises(ValueError):
            timeline.compose({"P01":a,"P02":fixtures.section("b")},{"joins":{"P01/S01":"ground"}})
        self.assertNotEqual(out.keys(fixtures.combine(),("a","b","c"),(1920,1080))[1],
                            out.keys(fixtures.combine(dict(end_frames=90)),("a","b","c"),(1920,1080))[1])

    def test_actual_attack_against_screen(self):
        r=fixtures.combine({"shots":{"P01/S01":{"fires":[dict(frame=121,sample=48800,tick=64)]}}})
        raw=np.zeros((96000,2),np.float32)
        c=r["clips"][0]
        with self.assertRaises(ValueError):
            native_audio.group_track(raw,[c])
        raw[48800]=.85
        result,log=native_audio.group_track(raw,[c])
        self.assertEqual(np.argmax(result[:,0]),121*400)
        self.assertEqual(log["events"][0]["basis"],"reviewed")
        c["post"]["fires"][0]["frame"]=55
        with self.assertRaises(ValueError):
            native_audio.group_track(raw,[c])

    def test_compact_archive_and_variation(self):
        note=dict(schema="style-notes/3",fps=120,master=dict(frames=100),
                  cameras=dict(T01=dict(mode="free",fps=240,end_exclusive=64,
                    keyframes=[[0,0,0,0,1,1,1,90,0]])),
                  edit=[dict(start=0,end=100,source="T01",purpose="跟闪",time_curve=[[0,0],[100,60]])])
        row=library.rows(note,"")
        library.annotate(row,style_notes.suggestions(note),library.catalog())
        self.assertIn("flash_track",row[0]["tags"])
        note["edit"][0]["end"]=50
        with self.assertRaises(ValueError):
            library.rows(note,"")
        p=test_techniques.plan((532,1072))
        b,r=test_techniques.run(p)
        self.assertTrue(r["variations"][0]["advice_only"])
        self.assertNotIn("variations",test_techniques.run(p,previous=b)[1])
        self.assertNotIn("variations",test_techniques.run(p,context=dict(pov_only=True))[1])

    def test_slow_burst_no_duplicate_or_stretched_transients(self):
        raw=np.zeros((24000,2),np.float32)
        edges=np.arange(0,24001,100)
        events=[("fire",12,9000),("fire",20,15000)]
        marks={events[0]:(9100,36000),events[1]:(15040,60000)}
        raw[9100:9300]=.7
        raw[15040:15240]=.8
        samples,log=native_audio.natural(raw,edges,[[7200,16400]],events,marks)
        self.assertEqual(len(log["islands"]),2)
        self.assertTrue(np.all(samples[36000:36200]==raw[9100:9300]))
        self.assertTrue(np.all(samples[60000:60200]==raw[15040:15240]))
        self.assertEqual(np.count_nonzero(samples[:,0]),400)
        with self.assertRaises(ValueError):
            native_audio.natural(raw,edges,[[7200,16400]],events+[("switch",18,13500)],marks)

    def test_advice_cannot_override_authorship_or_pov(self):
        p=test_techniques.plan()
        _,base=test_techniques.run(p)
        self.assertIn("observer",base["variations"][0]["parts"])
        self.assertNotIn("variations",test_techniques.run(p,context=dict(pov_only=True))[1])
        _,manual=test_techniques.run(p,brief=dict(shots={"S01":{"purpose":"只保留主观"}}))
        self.assertNotIn("variations",manual)

    def test_camera_and_time_independent(self):
        data=dict(trim=[0,192],flight=dict(seconds=2),
                  nodes=[dict(frame=i,xyz=[i,0,0],look_at=[i,50,0],fov=90,roll=0)
                         for i in (0,60,120,240)])
        result=handoff.route(data)
        self.assertEqual(result["keys"][2]["tick"],96)
        self.assertNotEqual(result["keys"][1]["tick"],48)
        data["nodes"][1]["frame"]=120
        with self.assertRaises(ValueError):
            handoff.route(data)

    def test_frame_pair(self):
        try:
            import cv2
        except ImportError:
            self.skipTest("run in tracking environment")
        rng=np.random.default_rng(41)
        frame=cv2.GaussianBlur(rng.integers(0,256,(1080,1920),np.uint8),(7,7),1.6)
        mat=np.array([[1.012,0,-8.52],[0,1.012,-8.48]])
        left=cv2.warpAffine(frame,mat,(1920,1080))
        check=handoff.estimate(left,frame)
        self.assertAlmostEqual(check["proposal"]["dx"],3,delta=.25)
        self.assertAlmostEqual(check["proposal"]["dy"],-2,delta=.25)
        with self.assertRaises(ValueError):
            handoff.estimate(np.zeros_like(frame),np.zeros_like(frame))

    def test_echo_and_demo_scope(self):
        x=np.random.default_rng(1).normal(100,32,(12,116,224)).astype("f")
        self.assertTrue(np.all(source_metrics.edge_echo(x)<.1))
        self.assertTrue(np.all(source_metrics.edge_echo((x+np.roll(x,5,axis=2))/2)>.22))
        case=test_production.Queue()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.prepare()
        case.mocks["quality"].side_effect=[dict(status="review",flags=["edge_echo"],windows=[]),
                                         dict(status="pass",flags=[],windows=[])]
        case.run_jobs("P01/T01","P01/T02","P02/T01")
        self.assertEqual(len(case.live),2)
        self.assertEqual(production.summary(case.state)["deferred"],["P01/T02"])
        self.assertEqual(case.tasks["P01/T02"]["attempts"],[])
        with self.assertRaises(ValueError):
            case.run_jobs("P01/T02")
        case.judge(verdict="minor")
        self.assertNotIn("deferred",production.summary(case.state))


@unittest.skipUnless(os.environ.get("CS2_CINEMATIC_TEST_MEDIA"),"requires local FFmpeg")
class Delivery(unittest.TestCase):
    def test_render_both_sizes_with_transitions(self):
        media=Path(os.environ["CS2_CINEMATIC_TEST_MEDIA"])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            work=root/"mix"
            work.mkdir()
            (root/"plates").mkdir()
            plate=root/"plates"/("a"*64+"-"+"c"*32+".mp4")
            def run(*args):
                sp.run([media/"ffmpeg.exe","-nostdin","-v","error","-xerror",*args],
                       cwd=work,check=True,timeout=180)
            run("-f","lavfi","-i","testsrc2=size=1920x1080:rate=120","-frames:v","24",
                "-preset","ultrafast","-c:v","libx264",plate)
            run("-f","lavfi","-i","sine=sample_rate=48000:duration=2","-ac","2","mix.wav")
            sample=out.soundtrack(media,work/"mix.wav",dict(offset=0,
                       phrases=[dict(at=16000,source=2000,overlap=2400)]),48000)
            self.assertEqual(sample.shape,(48000,2))
            self.assertTrue(np.isfinite(sample).all())
            cuts=[dict(frame=24,method="fpv",dx=6,dy=-4,scale=1.02,frames=10),
                  dict(frame=48,method="ground"),dict(frame=72,method="cover")]
            r=dict(clips=[dict(n=24)]*4,frames=96,kills={},cuts=cuts,overlays=[])
            for size in ((1920,1080),(3840,2160)):
                args=out.composite(media,work,r,[plate]*4,size)
                result=work/f"{size[0]}.mp4"
                run(*args,"-map","1:a:0","-af","atrim=end_sample=38400","-c:a","aac","-b:a","320k",*out.renderer.DELIVERY,result)
                qc=out.renderer.verify(media,result,r,size)
                self.assertEqual(qc["frames"],96)
                self.assertEqual(qc["color"],"bt709/tv")
                self.assertEqual(qc["pixel_format"],"yuv420p10le" if size[0]==3840 else "yuv420p")
