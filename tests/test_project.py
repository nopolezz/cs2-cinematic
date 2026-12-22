"""Offline interaction rules, real plan format and private resume boundaries."""
from copy import deepcopy
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import demo
import demo_index
import project as pj
import storyboard
from workflow import route
from test_storyboard import fixture


class Routing(unittest.TestCase):
    def test_music_as_background(self):
        for request in ("配上 BGM 直接给我成片", "按速剪做，带一点卡点", "剪个高光集锦，不要卡点",
                        "配乐就用这首，直接出片", "全自动剪，BGM 随意"):
            policy = route(request)
            self.assertEqual((policy["mode"], policy["review"], policy["delivery"]),
                             ("A", None, "1080p120"), request)

    def test_music_driven(self):
        for request in ("让击杀跟着音乐走", "全自动，击杀踩鼓点", "BGM 高光集锦", "用音乐的起伏编排"):
            policy = route(request)
            self.assertEqual((policy["mode"], policy["review"], policy["delivery"]),
                             ("B", "1080p120", "4K120"))

    def test_ambiguous_or_explicit(self):
        for request in ("Demo 放好了", "A 点，B 门", "单回合叙事还是 BGM 集锦", "只有一首BGM"):
            self.assertIsNone(route(request)["mode"])
        self.assertEqual(route("讲好这回合的故事")["mode"], "C")
        self.assertEqual(route("讲故事，再踩鼓点", "B")["mode"], "B")
        self.assertEqual(route("按鼓点，单回合叙事")["mode"], "C")
        self.assertEqual(route("工作流Ａ，最终输出4K120")["delivery"], "4K120")
        self.assertEqual(route("自动速剪，不要4K")["delivery"], "1080p120")
        self.assertEqual(route("BGM集锦，只要1080P")["delivery"], "1080p120")


class Projects(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.local = pj.setup.owned(self.root, True)
        self.music = self.root/"track.m4a"
        self.music.write_bytes(b"test fixture only")
        self.video = self.root/"stub.mp4"
        self.video.write_bytes(b"test receipt only, not rendered video")
        self.demos, self.plans = [], []
        for i in range(2):
            path = self.root/f"map-{i}.dem"
            path.write_bytes(b"PBDEMS2\0"+bytes([i]))
            plan = fixture()
            plan["takes"][2]["fps"] = 480
            plan.update(sha256=demo_index.fingerprint(path), map=f"arena{i}", demo=path.name,
                        round_start=1, round_end=300, range=[1, 300])
            for k in plan["kills"]:
                k.update(kind="player_death", attacker=dict(id="1", team=2),
                         actor=dict(id=str(k["tick"]), team=3), weapon="ak47")
            meta = dict(schema="cs2-index/1", sha256=plan["sha256"], map=plan["map"],
                        roster=[dict(id="1", name="Game", aliases=["Game"])],
                        rounds=[dict(round=2, start=1, end=300, events=plan["kills"])])
            self.demos.append(path)
            self.plans.append(demo.save(self.local, meta, plan, json_only=True)/"plan.json")

    def make(self, mode="A", **kwargs):
        p = pj.new(self.root, "作品", route("", mode), self.demos, player="Game", plans=self.plans, **kwargs)
        self.key, self.version = p["id"], 1
        return p

    def change(self, action, value, **kwargs):
        p = pj.update(self.root, self.key, self.version, action, value, **kwargs)
        self.version = p["revision"]
        return p

    def test_cli_identity_and_no_side_effects(self):
        with redirect_stdout(StringIO()) as out:
            pj.main(["new","测试","--request","选个工作流","--demo",str(self.demos[0])], self.root)
        self.assertIn("question", json.loads(out.getvalue()))
        self.assertFalse((self.local/"projects").exists())
        with redirect_stdout(StringIO()) as out:
            pj.main(["new","作品","--request","速剪","--demo",str(self.demos[0]),
                     "--plan",str(self.plans[0])], self.root)
        key = json.loads(out.getvalue())["id"]
        with redirect_stdout(StringIO()) as out:
            pj.main(["status",key,"--verify"], self.root)
        self.assertEqual(json.loads(out.getvalue())["kills"], 2)
        self.assertEqual([x.name for x in (self.local/"projects"/key).iterdir()], ["project.json"])
        self.assertFalse(list(self.root.rglob("*.html")))
        self.assertFalse(list((self.local/"projects").rglob("*.dem")))

    def test_design_and_cut_are_separate(self):
        state = self.make("B")
        self.assertIn("配乐", pj.summary(state)["next"])
        with self.assertRaises(ValueError):
            self.change("design", "方案")
        self.change("music", str(self.music))
        state = self.change("ideas", "没有，自动设计")
        self.assertNotIn("拍摄想法", pj.summary(state)["next"])
        state = self.change("design", "切到对手反打")
        with self.assertRaises(ValueError):
            self.change("review", str(self.video))
        state = self.change("approve-design", "确认本版设计")
        self.assertIn("1080p120", pj.summary(state)["next"])
        with self.assertRaises(ValueError):
            self.change("delivery", str(self.video))
        self.change("review", str(self.video))
        with self.assertRaises(ValueError):
            self.change("delivery", str(self.video))
        state = self.change("approve-cut", "确认全片")
        self.assertIn("4K120", pj.summary(state)["next"])
        self.assertNotIn("authorization", state)
        state = self.change("change", "补足命中反馈", clip="P01", shot="S03")
        self.assertIsNone(state["review"])
        self.assertIsNone(state["approved_cut"])
        self.assertIsNotNone(state["approved_design"])
        with self.assertRaises(ValueError):
            self.change("review", str(self.video))
        self.change("resolve", state["changes"][0]["id"])
        self.change("review", str(self.video))
        state = self.change("music", str(self.music))
        self.assertIsNone(state["approved_design"])
        self.assertIsNone(state["review"])

    def test_quick_cut_and_same_title_isolation(self):
        a = self.make()
        b = self.make("C")
        self.assertNotEqual(a["id"], b["id"])
        self.assertIn("初案", pj.summary(b)["next"])
        self.assertNotIn("初案", pj.summary(a)["next"])
        with self.assertRaises(ValueError):
            self.change("delivery", str(self.video))
        a = pj.update(self.root, a["id"], 1, "delivery", str(self.video))
        self.assertTrue(a["delivery"])
        self.assertEqual(pj.status(self.root,b["id"])["revision"], 1)
        with self.assertRaises(ValueError):
            pj.status(self.root, "../projects")

    def test_reopen_scope_and_stale_edit(self):
        self.make()
        state = self.change("order", "P02,P01")
        before = deepcopy(state["clips"])
        state = self.change("change", "开场慢一点", clip="P01", shot="S03")
        result = pj.status(self.root, self.key, full=True, clip="P02")
        self.assertEqual(state["clips"], before)
        self.assertEqual(result["segment"], before["P02"])
        self.assertEqual(result["changes"][0]["check"], ["P02/S03 → P01/S03"])
        with self.assertRaises(ValueError):
            pj.update(self.root, self.key, 1, "note", "过期")
        with self.assertRaises(ValueError):
            self.change("change", "没有这个镜头", clip="P01", shot="S42")
        with self.assertRaises(ValueError):
            self.change("change", "镜号重复", shot="S03")
        self.assertEqual(pj.status(self.root, self.key)["revision"], 3)

    def test_json_board_binding(self):
        self.make()
        plan = storyboard.read(self.plans[0])
        rev = storyboard.build(plan)
        folder = storyboard.save(self.root/"boards", rev, json_only=True)
        self.assertFalse((folder/"index.html").exists())
        with self.assertRaises(ValueError):
            self.change("board", str(folder/"storyboard.json"), clip="P02")
        self.change("board", str(folder/"storyboard.json"), clip="P01")
        with self.assertRaises(ValueError):
            self.change("board", str(folder/"storyboard.json"), clip="P01")
        self.assertEqual(storyboard.save(self.root/"boards",rev), folder)
        self.assertTrue((folder/"index.html").is_file())

    def test_plan_must_match_input_and_index(self):
        for field, value in [("sha256", "f"*64),("round",4),("kills",[]),("map","other")]:
            plan = storyboard.read(self.plans[0])
            plan[field] = value
            bad = self.plans[0].with_name("bad.json")
            bad.write_text(json.dumps(plan),encoding="utf8")
            with self.assertRaises(ValueError):
                pj.new(self.root, "作品", route("速剪"), self.demos, plans=[bad])
        with self.assertRaises(ValueError):
            pj.new(self.root, "作品", route("速剪"), self.demos, plans=self.plans, player="Another")
        with self.assertRaises(ValueError):
            pj.new(self.root, "作品", route("速剪"), self.demos*2)

    def test_changed_inputs_and_missing_media(self):
        self.make(music=self.music)
        stat = self.demos[0].stat()
        self.demos[0].write_bytes(b"PBDEMS2\0x")
        os.utime(self.demos[0], ns=(stat.st_atime_ns,stat.st_mtime_ns))
        self.assertIn("blocked", pj.status(self.root,self.key, full=True))
        with self.assertRaises(ValueError):
            self.change("delivery", str(self.video))
        self.music.unlink()
        self.assertIn("blocked", pj.status(self.root,self.key))

    def test_capture_metadata_is_not_the_media(self):
        p = self.make()
        report = self.root/"capture.json"
        raw = self.root/"raw"/"take0000"
        raw.mkdir(parents=True)
        data = dict(sha256=p["clips"]["P01"]["demo"], selection="T03",
                    job=dict(steam="1",begin=50,end=131,fps=480),
                    source=dict(frames=600),audio_seconds=1.25)
        report.write_text(json.dumps(data),encoding="utf8")
        (raw/"video.mp4").write_bytes(b"fixture")
        with self.assertRaises(ValueError):
            self.change("take", str(report), clip="P01")
        (raw/"audio.wav").write_bytes(b"fixture")
        with self.assertRaises(ValueError):
            self.change("take", str(report), clip="P02")
        self.change("take", str(report), clip="P01")
        self.assertNotIn("blocked", pj.status(self.root,self.key, full=True))
        (raw/"video.mp4").unlink()
        self.assertIn("blocked", pj.status(self.root,self.key))

    def test_failed_write_preserves_previous_revision(self):
        self.make()
        with patch.object(pj.setup,"commit",side_effect=OSError("busy")):
            with self.assertRaises(OSError):
                self.change("note", "不应写入")
        self.assertEqual(self.change("note", "重试")["revision"], 2)
        self.assertEqual(pj.status(self.root,self.key)["notes"], ["重试"])


if __name__ == "__main__":
    unittest.main()
