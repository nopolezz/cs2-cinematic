"""Offline 01-A tests. Fixtures contain neither user data nor game adapters."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import storyboard as sb


def fixture():
    plan = dict(schema="cs2-capture-plan/1", tick_rate=64, sha256="a"*64, map="test", round=2,
                player=dict(name="Game", id="1"), card="<b>Alias</b>", capture=dict(output_fps=120),
                highlights=dict(clutch_state="1v2", multikill="2K"), kills=[dict(tick=90),dict(tick=95)],
                shots=[], takes=[])
    for j, (kind, t) in enumerate([("runner", 60), ("shoulder", 90), ("pov", 90), ("finish", 180)], 1):
        sid, tid = f"S{j:02}", f"T{j:02}"
        target = "2" if j == 1 else "1"
        plan["shots"].append(dict(id=sid, source=tid, kind=kind, target=target, title=kind,
                                  event_tick=t, in_tick=t-30, out_tick=t+30, priority="B"))
        plan["takes"].append(dict(id=tid, shots=[sid], kind=kind, target=target,
                                  start_tick=t-40, end_tick=t+40))
    plan["shots"][2].update(kill_ticks=[90,95], protect_cut=[81,110], priority="A")
    return plan


class Storyboard(unittest.TestCase):
    def setUp(self):
        self.plan = fixture()
        self.patch = {"shots":{"S01":dict(level="required", locks=["必须拍到跑动"], before=["S03"]),
                               "S04":dict(level="flexible", allow=["focus"])}}

    def test_revision_and_no_implicit_approval(self):
        first = sb.build(self.plan, self.patch)
        original = deepcopy(first)
        second = sb.build(self.plan, {"shots":{"S04":{"movement":"向左平移"}}}, first, "review", "修改收尾")
        self.assertEqual(first, original)
        self.assertEqual(second["version"], 2)
        self.assertEqual(second["parent"], first["digest"])
        self.assertEqual(second["stage"], "review")
        self.assertEqual(second["mode"], "B")
        self.assertEqual(second["shots"][0]["locks"], ["必须拍到跑动"])
        self.assertEqual(second["shots"][3]["allow"], ["focus"])
        self.assertEqual(second["shots"][3]["movement"], "向左平移")
        self.assertNotIn("<b>Alias</b>", sb.page(second))
        self.assertIn("&lt;b&gt;Alias", sb.page(second))
        sb.check(self.plan, second)
        with self.assertRaises(ValueError):
            sb.build(self.plan, {"shots":{"S01":{"level":"optional"}}}, second)
        with self.assertRaises(ValueError):
            sb.build(self.plan, stage="approved")

    def test_owner_and_protected_run(self):
        with self.assertRaises(ValueError):
            sb.build(self.plan, {"owners":{"S03":"S01"}})
        b = sb.build(self.plan, {"owners":{"S03":"S02"}, "shots":{
            "S03":{"level":"optional"}, "S02":{"level":"required"}}})
        self.assertEqual(b["shots"][1]["protection"]["ticks"], [90,95])
        self.assertIsNone(b["shots"][2]["protection"])
        self.plan["shots"][1]["out_tick"] = 100
        with self.assertRaises(ValueError):
            sb.build(self.plan, b["brief"])

    def test_bad_input(self):
        for patch in [{"shots":{"S03":{"level":"optional"}}}, {"order":["S01"]*4},
                      {"shots":{"S02":{"target":"5"}}}, {"shots":{"S00":{}}},
                      {"shots":{"S03":{"allow":["distance"]}}}, {"shots":{"S03":{"after":["S04"]}}},
                      {"graphics":{"title":"1v5"}}, {"shots":{"S01":{"estimate_frames":-1}}},
                      {"shots":{"S01":{"direct_next":"S03"}}}, {"shots":{"S01":{"allow":["subject"]}}},
                      {"shots":{"S03":{"kill_ticks":[90]}}}, {"record":True}]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                sb.build(self.plan, patch)

    def test_consecutive_and_card(self):
        b = sb.build(self.plan, {"shots":{"S02":{"direct_next":"S03","estimate_frames":120}},
                                 "graphics":{"title":None,"card":"Alias"}})
        self.assertIn("直接接入 S03", sb.page(b))
        self.assertEqual(b["player"], "Game")
        self.assertIsNone(b["graphics"]["title"])
        with self.assertRaises(ValueError):
            sb.build(self.plan, {"order":["S02","S01","S03","S04"]}, b)

    def test_mismatch(self):
        b = sb.build(self.plan)
        for key, val in [("round",3), ("sha256","b"*64), ("card","Other")]:
            with self.assertRaises(ValueError):
                sb.check(dict(self.plan, **{key:val}), b)
        b["shots"][2]["protection"]["ticks"] = [90]
        b["digest"] = sb.digest({k:v for k,v in b.items() if k!="digest"})
        with self.assertRaises(ValueError):
            sb.check(self.plan, b)

    def test_mapping_and_groups(self):
        for field, value in [("source","T01"), ("target","2"), ("kill_ticks",[90]),
                             ("protect_cut",[91,100]), ("event_tick",130)]:
            p = deepcopy(self.plan)
            p["shots"][2][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                sb.build(p)

    def test_versioned_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            board = sb.build(self.plan)
            a = sb.save(root, board)
            self.assertEqual(a, sb.save(root, board))
            sb.check(self.plan, sb.read(a/"storyboard.json"))
            b = sb.save(root, sb.build(self.plan, self.patch, board))
            self.assertNotEqual(a,b)
            (a/"index.html").write_text("user")
            with self.assertRaises(ValueError):
                sb.save(root, board)
            self.assertEqual((a/"index.html").read_text(),"user")
            (root/"bad.json").write_text('{"shots":{},"shots":{}}')
            with self.assertRaises(ValueError):
                sb.read(root/"bad.json")


if __name__ == "__main__":
    unittest.main()
