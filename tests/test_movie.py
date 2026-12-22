"""Offline whole-cut, interruption, key isolation and cache safety checks."""
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import movie
import movie_cache as cache
import movie_render as output
import movie_timeline as timeline
import native_audio
import test_production


def section(label):
    c = dict(shot="S01",kind="pov",fps=480,source=label,origin=0,lo=0,hi=128,
             n=240,a=0,b=240,first=0,count=960,edges=list(range(0,961,4)),hits=[64],
             path="fixture",moments={"64":120},post={},focus={"push":.035},
             sequence=dict(id=1,role="combat",offset=0,frames=240),
             rhythm=dict(events=[["fire",64]],guards=[[45000,51000]],vectors=[[90,2.,1.]]),
             fingerprints=dict(video="video"+label,audio="audio"+label))
    return dict(fps=120,frames=240,kills={64:120},finish="opencl-1",rhythm={"audio":"native-pcm"},
                overlays=[],storyboard=dict(digest=label),clips=[c],round=1,sha256=label)


def combine(recipe=None, music="A"):
    return timeline.compose({"P01":section("map1"),"P02":section("map2")}, recipe or {},music)


class Timeline(unittest.TestCase):
    def test_equal_ticks_distinct_map_ownership_and_sync(self):
        r = combine(dict(sync={"event":"P02/64","ms":4532},joins={"P01/S01":"whip"}))
        self.assertEqual(r["kills"],{"P01/64":120,"P02/64":360})
        self.assertEqual((r["frames"],r["samples"]),(480,192000))
        self.assertEqual(r["mix"]["offset"]+360*400,4532*48)
        self.assertTrue(r["cuts"][0]["cross"])
        self.assertEqual(r["cuts"][0]["frame"],240)
        a,b = r["clips"]
        b["first"] = a["count"]
        groups = native_audio.contiguous([a,b])
        self.assertEqual(len(groups),2)
        logs = [dict(events=[dict(kind="fire",tick=64,sound_sample=100)]) for _ in groups]
        native_audio.duck_replays(groups,[np.ones((500,2)) for _ in groups],logs)
        self.assertTrue(all(log["events"][0]["primary"] for log in logs))

    def test_local_time_compensation_honors_every_kill_and_native_samples(self):
        r = combine({"shots":{"P01/S01":{"extend":36}}})
        self.assertEqual([c["n"] for c in r["clips"]],[276,204])
        self.assertEqual(r["sections"][1]["start"],276)
        self.assertEqual(r["kills"],combine()["kills"])
        self.assertEqual(r["frames"],480)
        for c in r["clips"]:
            pcm = np.ones((96000,2),dtype=np.float32)*.1
            track,log = native_audio.group_track(pcm,[c])
            self.assertEqual(len(track),c["n"]*400)
            self.assertEqual(log["events"][0]["error_ms"],0)
            self.assertTrue(np.all(np.diff(c["edges"])>=1))

    def test_refuse_overrun_or_stale_recipe(self):
        for recipe in ({"shots":{"P01/S01":{"extend":110}}},{"shots":{"P02/S01":{"extend":5}}},
                       {"sync":{"event":"P02/64","ms":100}},{"music_ms":float("nan")},
                       {"joins":{"P01/S01":"script"}},{"shots":{"S01":{"push":.01}}},
                       {"shots":{"P01/S01":{"push":1}}}):
            with self.subTest(recipe=recipe), self.assertRaises(ValueError):
                combine(recipe)
        with self.assertRaises(ValueError):
            combine({"music_ms":1},None)

    def test_locks_protect_action_graphics_and_flight(self):
        for change in ("flight","locks","graphics","fire"):
            a,b = section("A"),section("B")
            c = b["clips"][0]
            if change=="flight":
                c["post"]["flight"] = {}
            if change=="locks":
                c["limits"] = dict(locks=["keep"])
            if change=="graphics":
                a.update(style={},overlays=[dict(start=1,n=100)])
            if change=="fire":
                c["rhythm"]["guards"].append([0,4000])
            with self.subTest(change=change), self.assertRaises(ValueError):
                timeline.compose({"P01":a,"P02":b},{"shots":{"P01/S01":{"extend":4}}})

    def test_no_partial_or_false_events(self):
        for k,v in (("hits",[]),("n",239),("moments",{"64":99})):
            r = section("A")
            r["clips"][0][k] = v
            with self.assertRaises(ValueError):
                timeline.compose({"P01":r},{})

    def test_reuse_keys_and_approval(self):
        def keys(r):
            return output.keys(r,("x","y","z"),(1920,1080))
        start = keys(combine())
        for r in (combine(music="other"),combine({"shots":{"P02/S01":{"gain_db":-3}}})):
            self.assertEqual(start[:2],keys(r)[:2])
            self.assertNotEqual(start[2],keys(r)[2])
        new = keys(combine({"shots":{"P02/S01":{"push":.06}}}))
        self.assertEqual(start[0][0],new[0][0])
        self.assertNotEqual(start[0][1],new[0][1])
        different = combine()
        different["clips"][0]["fingerprints"]["video"]="new"
        self.assertNotEqual(start[0][0],keys(different)[0][0])
        self.assertEqual(start[0][1],keys(different)[0][1])
        state = dict(review={"sha256":"ok"},approved_cut="ok",changes=[])
        history = [(None,dict(movie="ok",size=[1920,1080],cut=start[2]))]
        output.approved(state,history,start[2])
        with self.assertRaises(ValueError):
            output.approved(state,history,new[2])
        state["changes"].append("pending")
        with self.assertRaises(ValueError):
            output.approved(state,history,start[2])

    def test_approval_requires_exact_review_even_if_music_only(self):
        state = dict(workflow={"mode":"B","delivery":"4K120"},review=None,approved_cut=None,changes=[])
        with self.assertRaises(ValueError):
            output.approved(state,[],"first")
        state["review"] = {"sha256":"a"}
        state["approved_cut"]="a"
        history = [(None,dict(movie="a",size=[1920,1080],cut="first"))]
        output.approved(state,history,"first")
        with self.assertRaises(ValueError):
            output.approved(state,history,"remix")

    def test_repeated_titles_preserve_text_and_global_offsets(self):
        a,b = section("A"),section("B")
        for item,name in zip((a,b),("one","two")):
            item.update(style={"card_color":"#FFFFFF"},overlays=[dict(kind="card",text=name,start=3,n=90)])
        r=timeline.compose({"P01":a,"P02":b},{})
        self.assertEqual([(o["text"],o["start"]) for o in r["overlays"]],[("one",3),("two",243)])


class Recovery(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.movie = combine()
        self.state = dict(id="v-x",revision=3,music=None)
        self.calls = []
        self.stop = True
        def sample(media,work,pair):
            i,c = pair
            self.calls.append(i)
            (work/f"{i:03}.mp4").write_bytes(b"plate")
            if i==1 and self.stop:
                raise InterruptedError()
            return dict(frames=c["n"],sampled=c["n"],motion=c["rhythm"]["vectors"],shutter=270)
        def mux(argv,**kwargs):
            argv[-1].write_bytes(b"complete")
        for obj,key,fn in ((output,"engine",lambda m:("x","y","z")),
                           (output.renderer,"compile_tools",lambda *a:None),
                           (output.renderer,"plate",sample),(output.sp,"run",mux),
                           (output,"mix",lambda *args:dict(mix={})),
                           (output.renderer,"verify",lambda *a,**kw:dict(decode="pass",size=list(kw["size"])))):
            self.stack.enter_context(patch.object(obj,key,fn))

    def run_cut(self,check=lambda:None):
        return output.render(self.root,self.root,self.state,self.movie,False,check)

    def test_crash_then_restart_and_music_change(self):
        with self.assertRaises(InterruptedError):
            self.run_cut()
        self.assertFalse(list(self.root.rglob("highlight.mp4")))
        self.assertFalse(list(self.root.rglob("work-*")))
        self.stop = False
        result = self.run_cut()
        self.assertEqual(result["reused"],["P01/S01"])
        self.assertEqual(self.calls,[0,1,1])
        self.assertEqual(self.run_cut()["reused"],"complete")
        self.movie = combine(music="swap")
        self.assertTrue(self.run_cut()["copy_video"])
        self.assertEqual(self.calls,[0,1,1])
        self.assertTrue(Path(result["path"]).exists())

    def test_project_changed_or_failed_qc_never_publishes(self):
        self.stop = False
        def stale():
            raise ValueError("revised")
        with self.assertRaises(ValueError):
            self.run_cut(stale)
        with patch.object(output.renderer,"verify",side_effect=ValueError),self.assertRaises(ValueError):
            self.run_cut()
        self.assertFalse(list(self.root.rglob("highlight.mp4")))
        self.assertEqual(self.run_cut()["rendered"],[])

    def test_corruption_recomputed_unrelated_files_preserved(self):
        with self.assertRaises(InterruptedError):
            self.run_cut()
        plate = next(self.root.rglob("*.mp4"))
        plate.write_bytes(b"other")
        foreign = plate.parent/"family.mp4"
        foreign.write_bytes(b"private")
        self.stop = False
        self.assertEqual(len(self.run_cut()["rendered"]),2)
        bank = cache.Bank(plate.parent.parent)
        with self.assertRaises(ValueError):
            bank.trim(0,done=True,free=0)
        self.assertEqual(plate.read_bytes(),b"other")
        self.assertEqual(foreign.read_bytes(),b"private")
        self.assertEqual(bank.evicted,10)

    def test_low_disk_stops_before_sampling(self):
        with patch.object(cache.shutil,"disk_usage",return_value=SimpleNamespace(free=0)):
            with self.assertRaises(ValueError):
                self.run_cut()
        self.assertEqual(self.calls,[])

    def test_writer_excludes_parallel_process(self):
        with cache.writer(self.root):
            with self.assertRaises(ValueError),cache.writer(self.root):
                pass
        with cache.writer(self.root):
            pass

    def test_altered_timeline_is_never_reused(self):
        self.stop=False
        path=Path(self.run_cut()["path"])
        path.with_name("timeline.json").write_text("{}",encoding="utf8")
        with self.assertRaises(ValueError):
            self.run_cut()
        self.assertEqual(path.read_bytes(),b"complete")


class Selection(unittest.TestCase):
    def test_queue_rebinds_only_reviewed_takes_after_revision(self):
        case = test_production.Queue()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.prepare()
        with self.assertRaises(ValueError):
            movie.selections(case.state,case.env)
        case.run_jobs(*case.tasks)
        for task in case.tasks:
            case.judge(task)
        case.state["revision"] += 1
        picks = movie.selections(case.state,case.env)
        self.assertEqual(list(picks),["P01","P02"])
        self.assertNotEqual(picks["P01"]["pins"],picks["P02"]["pins"])
        with patch.dict(case.state["workflow"],mode="B"):
            with self.assertRaises(ValueError):
                movie.selections(case.state,case.env)
        with patch.dict(case.state,history=[]):
            with self.assertRaises(ValueError):
                movie.selections(case.state,case.env)
        case.tasks["P01/T01"]["binding"]="modified"
        with self.assertRaises(ValueError):
            movie.selections(case.state,case.env)
        case.mocks["launch"].assert_not_called()
