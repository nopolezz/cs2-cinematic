"""02-C1/C2: all game and account boundaries are replaced, including failure paths."""
from contextlib import ExitStack, redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import demo
import demo_index
import production as prod
import project
import storyboard
import workflow
from test_camera_motion import fixture


class Queue(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.local = prod.setup.owned(self.root, True)
        self.env = self.local, {"cs2": self.root, "steam": self.root}, self.root
        self.profile = Mock(steam=self.root)
        self.profile.current.return_value = {"display": b"original"}
        self.profile.status.return_value = {"pending":False}
        self.live = []
        self.problem = None
        self.setup_failure = False
        self.counter = 0
        self.mocks = {}
        for module, name, replacement in (
            (prod.setup, "ROOT", self.root),
            (prod, "environment", Mock(return_value=self.env)),
            (prod.guard, "Guard", Mock(return_value=self.profile)),
            (prod.guard, "active_user", Mock(return_value=7)),
            (prod.guard, "game_closed", Mock()),
            (prod.guard, "launch_digest", Mock(return_value="unchanged")),
            (prod.batch.capture, "launch", Mock(side_effect=AssertionError("never launch"))),
            (prod.batch.capture, "capture", Mock(side_effect=self.fake_capture)),
            (prod.shutil, "disk_usage", Mock(return_value=SimpleNamespace(free=10**13))),
            (prod.plan, "quality", Mock(return_value=dict(status="pass", flags=[], windows=[])))):
            self.mocks[name] = stack.enter_context(patch.object(module, name, replacement))
        paths, plans = [], []
        for i in range(2):
            f = self.root/f"{i}.dem"
            f.write_bytes(b"PBDEMS2\0"+bytes([i]))
            p = fixture()
            p.update(sha256=demo_index.fingerprint(f), map=f"test{i}", demo=f.name,
                     round_start=300, round_end=1300, range=[300,1300])
            meta = dict(sha256=p["sha256"], map=p["map"], schema="cs2-index/1",
                        roster=[dict(id="7", name=p["player"]["name"], aliases=[p["player"]["name"]])],
                        rounds=[dict(round=1,start=300,end=1300,events=[])])
            paths.append(f)
            plans.append(demo.save(self.local,meta,p,json_only=True)/"plan.json")
        self.state = project.new(self.root, "联测", workflow.route("速剪"), paths, plans=plans)
        self.path = project.location(self.root,self.state["id"])

    def fake_capture(self, args, *, override, expected, account):
        digest, job = expected
        if not args.record:
            if self.setup_failure and args.shot == "T02":
                raise ValueError("预检失败")
            return None
        self.live.append((args.shot, job, digest))
        if self.problem == "timeout":
            raise prod.subprocess.TimeoutExpired("fixture", 1)
        if self.problem == "interrupt":
            raise KeyboardInterrupt()
        self.counter += 1
        folder = self.local/"takes"/(args.shot+f"-CINE{self.counter:012x}")
        raw = folder/"raw"/"take0000"
        raw.mkdir(parents=True)
        (folder/"preview.mp4").write_bytes(b"preview")
        (raw/"video.mp4").write_bytes(b"test video")
        if self.problem != "audio":
            (raw/"audio.wav").write_bytes(b"test audio")
        conf = dict(restored=True, exact=self.problem!="restore", pending=False, launch_match=True)
        data = dict(sha256=digest, selection=args.shot, job=job, config=conf,
                    source=dict(fps=job["fps"],frames=450),preview=dict(fps=120, frames=225),
                    usable_source_frames=450,audio_seconds=1.875)
        (folder/"capture.json").write_text(json.dumps(data),encoding="utf8")
        if self.problem == "account":
            self.mocks["active_user"].return_value = 8
        if self.problem == "config":
            self.profile.current.return_value = {"display": b"other"}
        if self.problem == "pause":
            (self.path.parent/("pause-"+self.state["queue"]["id"])).touch()
        return folder

    def prepare(self, only=None):
        prod.prepare(self.path,self.state,self.env,only)
        self.state = project.read(self.path)
        self.tasks = self.state["queue"]["tasks"]

    def run_jobs(self, *labels, **opts):
        prod.run(self.path,self.state,self.env,record=True,select=labels,**opts)

    def judge(self, name="P01/T01", verdict="keep"):
        item = self.tasks[name]["candidates"][0]
        prod.decide(self.path,self.state,self.env,name,item["folder"],verdict)

    def test_offline_cli_and_no_implicit_record(self):
        with redirect_stdout(io.StringIO()) as out:
            prod.main(["prepare",self.state["id"],"--expect","1"],self.root)
        s = json.loads(out.getvalue())
        self.assertEqual(s["counts"], {"queued":4})
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            prod.main(["run", self.state["id"], "--expect","2","--select","P01/T01"],self.root)
        with self.assertRaises(ValueError):
            prod.run(self.path,self.state,self.env,record=False,select=["P01/T01"])
        self.mocks["active_user"].assert_not_called()
        self.mocks["capture"].assert_not_called()
        self.assertFalse(list(self.root.rglob("*.html")))

    def test_exact_selection_and_scoped_numbers(self):
        self.prepare(["P01/S01","P02/T01"])
        self.assertEqual(self.tasks["P01/S01"]["start"],500)
        self.assertEqual(self.tasks["P02/T01"]["start"],470)
        for bad in [(),("T01",),("P01/T01",),("P01/S01","P01/S01")]:
            with self.assertRaises(ValueError):
                self.run_jobs(*bad)
        self.mocks["capture"].assert_not_called()
        self.run_jobs("P01/S01","P02/T01")
        self.assertEqual([r[0] for r in self.live],["S01","T01"])
        self.assertNotEqual(self.live[0][2],self.live[1][2])
        self.assertEqual([a["clip"] for a in self.state["assets"]],["P01","P02"])
        self.assertEqual(len(list(self.local.rglob("batch.json"))),2)
        self.assertFalse(list(self.local.rglob("*.html")))
        self.mocks["launch"].assert_not_called()

    def test_reuse_and_changed_file(self):
        self.prepare()
        self.run_jobs("P01/T01")
        self.prepare()
        self.assertEqual(self.tasks["P01/T01"]["state"],"review")
        with self.assertRaises(ValueError):
            self.run_jobs("P01/T01")
        self.assertEqual(len(self.live),1)
        next(self.local.rglob("video.mp4")).write_bytes(b"altered")
        with self.assertRaises(ValueError):
            self.judge()

    def test_use_parent_pov_without_broadening_shot_consent(self):
        self.prepare(["P01/T02"])
        self.run_jobs("P01/T02")
        self.prepare(["P01/S02","P02/S02"])
        existing=self.tasks["P01/S02"]
        self.assertEqual(existing["state"],"review")
        self.assertEqual(existing["candidates"][0]["selection"],"T02")
        self.judge("P01/S02")
        self.assertEqual(self.tasks["P01/S02"]["state"],"selected")
        with self.assertRaises(ValueError):
            self.run_jobs("P02/T02")
        self.run_jobs("P02/S02")
        self.assertEqual([r[0] for r in self.live],["T02","S02"])
        self.assertEqual(self.live[-1][1]["begin"],500)
        self.assertEqual(self.live[-1][1]["end"],565)

    def test_pinned_source_and_cached_qc_survive_replanning(self):
        self.prepare()
        self.run_jobs("P01/T01")
        self.judge()
        self.prepare()
        self.assertEqual(self.tasks["P01/T01"]["state"], "selected")
        self.assertEqual(len(self.live), 1)
        self.mocks["quality"].assert_called_once()
        detail = prod.summary(self.state,True)
        self.assertEqual(detail["work"]["transitions"], [["P01/S02","P02/S01"]])
        self.assertEqual(detail["picks"]["P01/T01"],self.tasks["P01/T01"]["selected"])
        with self.assertRaises(ValueError):
            self.run_jobs("P01/T01")

    def test_race_with_another_completed_take(self):
        self.prepare()
        spec = prod.bind(self.state, self.env)["P01/T01"]
        first = spec["choices"][0]
        self.fake_capture(SimpleNamespace(shot=first["id"],record=True), account=None,
                          override=None, expected=(spec["plan"]["sha256"],first["job"]))
        with self.assertRaisesRegex(ValueError,"避免重复"):
            self.run_jobs("P01/T01")
        self.mocks["capture"].assert_not_called()

    def test_asset_vanishes_before_planning(self):
        self.prepare()
        self.run_jobs("P01/T01")
        next(self.local.rglob("audio.wav")).unlink()
        with self.assertRaises(ValueError):
            prod.main(["prepare",self.state["id"],"--expect",str(self.state["revision"])],self.root)
        self.assertEqual(len(self.live),1)

    def test_ambiguous_observation_does_not_trigger_retake(self):
        self.prepare()
        self.mocks["quality"].return_value = dict(status="review",flags=["jump"],windows=[])
        self.run_jobs("P01/T01")
        self.assertEqual(self.tasks["P01/T01"]["state"],"review")
        with self.assertRaises(ValueError):
            self.run_jobs(retakes=["P01/T01"],limit=1)
        self.judge(verdict="minor")
        self.assertTrue(self.tasks["P01/T01"]["post_review"])
        self.assertEqual(len(self.live),1)

    def test_camera_retake_budget_shared_between_maps(self):
        self.prepare()
        self.run_jobs("P01/T01","P02/T01")
        self.judge(verdict="wall")
        self.judge("P02/T01","obstruction")
        self.assertEqual(self.tasks["P01/T01"]["state"],"retake")
        with self.assertRaises(ValueError):
            self.run_jobs("P01/T01")
        with self.assertRaises(ValueError):
            self.run_jobs(retakes=["P01/T01","P02/T01"],limit=1)
        self.run_jobs(retakes=["P01/T01"],limit=1)
        self.assertNotEqual(self.live[0][1]["keys"],self.live[-1][1]["keys"])
        self.assertEqual(self.state["queue"]["used"],1)
        self.prepare()
        self.assertEqual(self.tasks["P02/T01"]["state"],"retake")
        self.assertEqual(self.tasks["P01/T01"]["state"],"review")
        with self.assertRaises(ValueError):
            self.run_jobs(retakes=["P02/T01"],limit=1)
        self.assertEqual(len(self.live),3)

    def test_locked_move_cannot_be_replaced(self):
        p = storyboard.read(Path(self.state["clips"]["P01"]["plan"]["path"]))
        spec = dict(move="locked",sha256=p["sha256"],shot="S01",
                    keys=[dict(k,fov=55,roll=0) for k in p["shots"][0]["camera"]["keys"]])
        board = storyboard.build(p,{"shots":{"S01":{"camera":spec}}},stage="review")
        folder = storyboard.save(self.root/"sb",board,json_only=True)
        self.state = project.update(self.root,self.state["id"],1,"board",folder/"storyboard.json",clip="P01")
        self.prepare()
        self.run_jobs("P01/T01")
        self.judge(verdict="wall")
        self.assertEqual(self.tasks["P01/T01"]["state"],"blocked")
        with self.assertRaises(ValueError):
            self.run_jobs(retakes=["P01/T01"],limit=5)

    def test_no_silent_loss_of_key_action(self):
        self.prepare()
        self.run_jobs("P01/T02")
        self.judge("P01/T02","missing_action")
        self.assertEqual(self.tasks["P01/T02"]["state"],"blocked")
        self.assertIn("P01/T02",prod.summary(self.state)["issues"])

    def test_paused_and_completed_items_not_replayed(self):
        self.prepare()
        self.problem = "pause"
        self.run_jobs("P01/T01","P02/T02")
        self.assertTrue(self.state["queue"]["paused"])
        self.assertEqual(len(self.live),1)
        self.assertEqual(self.tasks["P02/T02"]["state"],"queued")
        with self.assertRaises(ValueError):
            self.run_jobs("P02/T02")
        next(self.path.parent.glob("pause-*")).unlink()
        self.problem = None
        self.run_jobs("P02/T02")
        self.assertEqual(len(self.live),2)
        self.assertFalse(self.state["queue"]["paused"])

    def test_no_live_calls_if_any_preflight_fails(self):
        self.prepare()
        self.setup_failure = True
        with self.assertRaises(ValueError):
            self.run_jobs("P01/T01","P01/T02")
        self.assertFalse(self.live)
        self.assertEqual(prod.summary(self.state)["counts"],{"queued":4})

    def test_unapproved_design_and_stale_revision(self):
        self.state["workflow"]=workflow.route("单回合叙事")
        self.prepare()
        with self.assertRaises(ValueError):
            self.run_jobs("P01/T01")
        project.update(self.root,self.state["id"],2,"note","已变更")
        with self.assertRaises(ValueError):
            prod.current(project.read(self.path))
        self.mocks["capture"].assert_not_called()

    def test_disk_and_recovery_blocks(self):
        self.prepare()
        self.mocks["disk_usage"].return_value.free=0
        with self.assertRaises(ValueError):
            self.run_jobs("P01/T01")
        self.mocks["disk_usage"].return_value.free=10**13
        self.profile.status.return_value={"pending":True}
        with self.assertRaises(ValueError):
            self.run_jobs("P01/T01")
        self.mocks["capture"].assert_not_called()

    def test_attempt_charged_on_failed_retake(self):
        self.prepare()
        self.run_jobs("P01/T01")
        self.judge(verdict="obstruction")
        self.problem="timeout"
        with self.assertRaises(prod.subprocess.TimeoutExpired):
            self.run_jobs(retakes=["P01/T01"],limit=1)
        self.assertEqual(project.read(self.path)["queue"]["used"],1)

    def test_mismatch_does_not_start(self):
        self.prepare()
        self.tasks["P01/T01"]["binding"]="old"
        with self.assertRaises(ValueError):
            self.run_jobs("P01/T01")
        self.mocks["capture"].assert_not_called()

    def test_quality_error_stops_batch(self):
        self.prepare()
        self.mocks["quality"].side_effect = ValueError("损坏")
        with self.assertRaises(ValueError):
            self.run_jobs("P01/T01","P02/T01")
        self.assertEqual(len(self.live),1)
        self.assertFalse(self.state["assets"])
        self.assertEqual(self.tasks["P01/T01"]["state"],"stopped")


def simulate_failure(problem, exception=ValueError):
    def test(self):
        self.prepare()
        self.problem=problem
        with self.assertRaises(exception):
            self.run_jobs("P01/T01","P02/T01")
        q = project.read(self.path)["queue"]
        self.assertEqual(q["tasks"]["P01/T01"]["state"],"stopped")
        self.assertEqual(q["tasks"]["P02/T01"]["state"],"queued")
        self.assertEqual(len(self.live),1)
        with self.assertRaises(ValueError):
            self.run_jobs("P02/T01")
        self.assertEqual(len(self.live),1)
    return test


for case in ("config","account","restore","audio","timeout","interrupt"):
    setattr(Queue,"test_stop_"+case,simulate_failure(case,{"timeout":prod.subprocess.TimeoutExpired,
                                                          "interrupt":KeyboardInterrupt}.get(case, ValueError)))


if __name__ == "__main__":
    unittest.main()
