"""Retakes never replace a reviewed camera by capture time alone."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import edit
import retakes


class Retakes(unittest.TestCase):
    def setUp(self):
        self.board = {"shots":[dict(id="S04", level="required"), dict(id="S02", level="optional")]}
        self.shot = dict(id="S04", kind="reverse", event_tick=44, in_tick=10, out_tick=76,
                         source="T04", edit_choice=dict(level="required", post={"trim":[20,68]}))
        self.a, self.b = ["S04-CINE"+c*12 for c in "ab"]
        self.options = [(10, Path(self.a), {"status":"match"}), (20, Path(self.b), {"status":"error"})]

    def resolve(self, requested=None, review=False):
        matches={"S04":self.options}
        with patch("post.decisions",return_value=[self.shot]), patch("consistency.camera_status",
                side_effect=lambda p,s,c,r: (r["status"],"机位检查")):
            retakes.resolve({},self.board,matches,requested or {},review,None,lambda: Path("."))
        return matches["S04"][0][1].name

    def test_older_camera_and_same_tick_comparison(self):
        with patch("retakes.comparison") as compare:
            self.assertEqual(self.resolve(review=True), self.a)
            self.assertEqual(len(compare.call_args.args[2][0][1]), 2)
        self.assertEqual(retakes.samples(self.shot), [26,44,61])
        self.assertEqual(retakes.samples(self.shot,[{"tick":34},{"tick":44},{"tick":68}]),[26,34,44,61])

    def test_same_camera_requires_choice(self):
        self.options[1][2]["status"]="match"
        with patch("retakes.comparison") as compare, self.assertRaisesRegex(ValueError,"--take"):
            self.resolve()
        compare.assert_called_once()
        self.assertEqual(self.resolve({"S04":self.b}),self.b)

    def test_cannot_fall_back_or_override_locked_camera(self):
        for name in (self.b,"S04-CINE"+"c"*12):
            with self.assertRaisesRegex(ValueError,"指定素材"):
                self.resolve({"S04":name})

    def test_only_reviewed_ids(self):
        one="S04="+self.a
        for picks in ([one,one],["S02="+self.a],["S04=../bad"],["S04="+self.b+"/file"]):
            with self.assertRaises(ValueError):
                retakes.choices(picks,self.board)
        args=edit.parse_args(["p","--storyboard","b","--take",one,"--no-card"])
        self.assertEqual(retakes.choices(args.take,self.board),{"S04":self.a})

    def test_missing_frame_is_never_a_success(self):
        with tempfile.TemporaryDirectory() as t:
            groups=[(self.shot,[(Path(self.a),{},"<unknown>")],None)]
            retakes.comparison(None,Path(t),groups)
            page=(Path(t)/"retakes.html").read_text(encoding="utf8")
            self.assertIn("抽帧失败",page)
            self.assertIn("&lt;unknown&gt;",page)
            self.assertNotIn("<img",page)
