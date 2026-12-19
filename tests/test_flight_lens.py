"""Opt-in flight lens, in output-frame time. No game, GPU or recordings required."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import finish
try:
    import numpy
except ImportError:
    numpy=None
if numpy is not None:
    import render_edit


class FlightLens(unittest.TestCase):
    def test_zoom_matches_pov_at_both_ends(self):
        lens=dict(kind="rotate",flight=True)
        z=[finish.lens_zoom(lens,i,1284) for i in range(1284)]
        self.assertEqual(z,z[::-1])
        self.assertEqual(z[0],1.024)
        self.assertAlmostEqual(z[17],1.043)
        self.assertTrue(all(abs(x-1.062)<1e-10 for x in z[34:-34]))
        self.assertTrue(all(a<b for a,b in zip(z[:34],z[1:35])))
        self.assertLess(z[1]-z[0],z[17]-z[16])
        self.assertEqual(finish.lens_zoom(lens,0,1),1.024)

    def test_defaults_and_custom_focus_do_not_leak(self):
        post={"flight":{"seconds":10.7}}
        clips=[dict(shot="S01",kind="rotate",post=post),
               dict(shot="S02",kind="rotate",post=post),
               dict(shot="S03",kind="rotate"),
               dict(shot="S04",kind="pov",post=post)]
        finish.configure({"clips":clips},{"S02":{"blur":.25}})
        a,b,c,d=[c["focus"] for c in clips]
        self.assertEqual((a["blur"],a["push"],a["end"]),(.6,0,[.5,.5,.65,.69]))
        self.assertEqual(b,dict(a,blur=.25))
        self.assertEqual(c,finish.settings("rotate"))
        self.assertEqual(d,finish.settings("pov"))
        for i in (0,25,124):
            for kind in ("pov","reverse","rotate"):
                self.assertEqual(finish.lens_zoom(dict(kind=kind),i,125),
                                 finish.camera_zoom(kind,i,125))

    @unittest.skipIf(numpy is None,"Requires NumPy")
    def test_plate_sends_only_the_matched_lens_flag_and_masks_replay_text(self):
        class Captured(Exception):
            pass
        with tempfile.TemporaryDirectory() as tmp:
            work=Path(tmp)
            def capture(steps):
                pre=steps[0]
                params=json.loads(Path(steps[-2][-1]).read_text(encoding="utf8"))
                self.assertEqual("delogo=x=1751:y=7:w=163:h=24" in pre,masked)
                self.assertEqual(params.get("flight",False),matched)
                self.assertNotIn("post",params)
                raise Captured
            flight={"flight":{"seconds":10.7}}
            for kind,post,matched,masked in (("rotate",flight,True,True),
                                             ("rotate",{},False,False),
                                             ("rotate",{"flight":{}},False,False),
                                             ("reverse",flight,False,False),
                                             ("pov",{},False,True)):
                c=dict(kind=kind,post=post,first=0,fps=480,count=4,n=1,edges=[0,4],
                       path=tmp,focus=finish.settings(kind,post=post),moments={})
                with self.subTest(kind=kind,post=post),patch.object(render_edit,"pipeline",capture):
                    with self.assertRaises(Captured):
                        render_edit.plate(work,work,(0,c))
