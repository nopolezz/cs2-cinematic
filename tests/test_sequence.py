"""Offline sequence and spatial shutter checks. No game access."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import sequence
import finish
try:
    import numpy as np
except ImportError:
    np = None
if np is not None:
    import rhythm
    import directional
    import native_audio


def shot(kind, tick, duration=64, rate=240):
    return dict(shot="A",lo=tick,hi=tick+duration,first=0,fps=rate,kind=kind,
                count=duration*rate//64,moments={},hits=[])


class CutGroups(unittest.TestCase):
    def test_break_on_time_reverse_or_gap(self):
        a=shot("rotate",10)
        self.assertTrue(sequence.related(a,shot("rotate",104)))
        self.assertFalse(sequence.related(a,shot("rotate",200)))
        self.assertFalse(sequence.related(a,shot("rotate",48)))
        self.assertFalse(sequence.related(a,shot("objective",74)))

    def test_combat_requires_continuity(self):
        self.assertTrue(sequence.related(shot("pov",10),shot("runner",74)))
        self.assertFalse(sequence.related(shot("pov",10),shot("runner",80)))

    def test_no_second_zoom_at_splice(self):
        s=shot("rotate",0)
        s.update(n=75,sequence=dict(role="travel",offset=75,frames=300))
        self.assertEqual(finish.lens_clock(s,0),(75,300))
        self.assertLess(finish.camera_zoom("rotate",*finish.lens_clock(s,0)),1.07)


@unittest.skipIf(np is None,"Requires NumPy")
class MotionTests(unittest.TestCase):
    def test_motion_not_brightness(self):
        rng=np.random.default_rng(4)
        img=rng.integers(0,200,(90,160),dtype=np.uint8)
        for dy,dx in ((0,2),(3,0),(-2,-4),(0,0)):
            flow=directional.translation(np.stack([img,np.roll(img,(dy,dx),(0,1))+20]))
            np.testing.assert_allclose(flow[0],[12*dx,12*dy],atol=.7)
        self.assertFalse(directional.translation(np.zeros((4,90,160),np.uint8)).any())

    def test_no_cross_cut_smear(self):
        flow=np.tile([60.,0.],(119,1))
        edges=np.arange(121)*4
        lock=np.zeros(480,bool)
        lock[140:280]=True
        v=directional.vectors(flow,edges,480,"pov",lock)
        self.assertTrue(all(0<i<119 and y==0 for i,x,y in v))
        self.assertLess(max(x for i,x,y in v if 40<i<60),4.)
        self.assertGreater(max(x for i,x,y in v),10.)
        self.assertFalse(directional.vectors(flow,edges,480,"identity",lock))

    def test_reflow_preserves_kills(self):
        r=object.__new__(rhythm.Rhythm)
        r.actions={i:("run",15,170) for i in range(300)}
        r.last=220
        r.media=None
        r.locks=[(24,"switch",3,6),(144,"switch",3,6),(220,"fire",7,13)]
        block=[shot("rotate",i*64,rate=(480 if i==1 else 240)) for i in range(3)]
        block.append(dict(shot("pov",192,rate=480),hits=[220],moments={"220":None}))
        def motion(media,c,first,count):
            return np.zeros(count),None
        with patch("rhythm.motion",side_effect=motion):
            frames,kills=sequence.reflow(block,r)
        self.assertEqual(frames,sum(c["n"] for c in block))
        self.assertEqual(kills[220],block[-1]["a"]+block[-1]["moments"]["220"])
        for cut in sequence.review(block)[:2]:
            self.assertTrue(cut["linked"])
            self.assertGreater(cut["entry"],1.64)
            self.assertLess(abs(cut["entry"]-cut["exit"]),.03)
        for c in block:
            samples=c["count"]*48000//c["fps"]
            x=np.zeros((samples,2),np.float32)
            out,audit=native_audio.group_track(x,[c])
            self.assertEqual(len(out),c["n"]*400)
            for event in audit["events"]:
                self.assertLess(abs(event["error_ms"]),.1)
        self.assertTrue(np.all(np.diff(block[-1]["edges"])>=1))
