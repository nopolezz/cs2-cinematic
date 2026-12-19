"""Offline creation, assembly and safety checks for a continuous replay and a POV flight."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import test_extra_coverage as fixtures
import coverage_brief as cb
import flight
import storyboard as sb
import cutlist

try:
    import numpy as np
    import rhythm
except ImportError:
    np=None


class Flight(unittest.TestCase):
    def setUp(self):
        self.plan=fixtures.Coverage().plan(replay=(1,3),flight_after=3)
        self.route=dict(seconds=14,points=[
            dict(at=.8,xyz=[1050,120,210],look_at="hero"),
            dict(at=6,xyz=[1600,490,310],look_at="opponent"),
            dict(at=10,xyz=[1640,565,120],look_at="opponent"),
            dict(at=13,xyz=[2150,100,115],look_at=[2300,110,50])])

    def test_modes(self):
        for options in (dict(replay=(1,3)),dict(replay=(2,4)),dict(flight_after=3),
                        dict(replay=(1,3),flight_after=3)):
            with self.subTest(**options):
                plan=fixtures.Coverage().plan(**options)
                original=deepcopy(plan)
                b=cb.draft(plan,self.route if "flight_after" in options else None)
                sb.check(plan,b)
                self.assertEqual(original,plan)
                active=[s for s in b["shots"] if s["level"]!="optional"]
                self.assertEqual([t for s in active if s["protection"] for t in s["protection"]["ticks"]],
                                 [800,1120,1135,2580])
                if "replay" in options:
                    r=next(s for s in active if s["kind"]=="reverse")
                    self.assertEqual(r["post"]["replay_audio"],"perspective")
                    self.assertNotIn("tail_audio",r["post"])
                if "flight_after" in options:
                    i=next(i for i,s in enumerate(active) if s["kind"]=="rotate")
                    self.assertEqual([s["kind"] for s in active[i-1:i+2]],["pov","rotate","pov"])
                    self.assertTrue(2<len(active[i]["camera"]["keys"])<=256)
                    self.assertEqual(active[i]["estimate_frames"],1680)
                    self.assertEqual(active[i+1]["post"]["tail_audio"],"natural")

    def test_key_clock(self):
        grid=flight.clock(dict(seconds=10.7),100,1025)
        self.assertEqual(len(grid),1285)
        self.assertEqual((grid[0],grid[-1]),(100,1025))
        self.assertAlmostEqual(grid[1]-grid[0],64/120,places=4)
        self.assertEqual(flight.clock(dict(seconds=10.7,ticks=grid),100,1025),grid)
        broken=grid[:]
        broken[201]=broken[200]
        for spec in (dict(seconds=10.7,ticks=broken),dict(seconds=10.7,ticks=grid[:-1]),
                     dict(seconds=2),dict(seconds=10.71),dict(seconds=True),dict(seconds=35)):
            with self.assertRaises(ValueError):
                flight.clock(spec,100,1025)

    def test_reject_invalid_joins_and_options(self):
        b=cb.draft(self.plan,self.route)
        flight_shot=next(s for s in b["shots"] if s["kind"]=="rotate")
        cam=deepcopy(flight_shot["camera"])
        cam["keys"][-1]["xyz"][0]+=50
        for bad in (dict(camera=cam),dict(post=dict(pace=[[0,1],[1,1]])),
                    dict(post=dict(replay_audio="perspective")),dict(post=dict(tail_audio="natural")),
                    dict(estimate_frames=77)):
            with self.assertRaises(ValueError):
                sb.build(self.plan,dict(shots={flight_shot["id"]:bad}),b)
        nxt=next(s for s in b["shots"] if s["id"]==flight_shot["direct_next"])
        a,z=nxt["post"]["trim"]
        with self.assertRaises(ValueError):
            sb.build(self.plan,dict(shots={nxt["id"]:dict(post=dict(trim=[a+1,z]))}),b)
        with self.assertRaises(ValueError):
            cb.draft(self.plan,dict(self.route,points=self.route["points"][::-1]))

    @unittest.skipUnless(np is not None,"needs the editing environment")
    def test_room_tone_only_from_reviewed_span(self):
        import native_audio
        room=dict(shot="S01",start_tick=1640,ms=250,gain_db=0)
        log=[dict(shots=["S02"])]
        src=dict(shot="S01",kind="pov",origin=1576)
        dst=dict(shot="S02",kind="rotate",n=120,b=240,post=dict(ambience=room))
        audio=np.zeros((96000,2),float)
        def bed(c,start,n):
            self.assertIs(c,src)
            self.assertEqual((start,n),(1,12000))
            return np.full((n,2),.001)
        native_audio.room_tone(audio,[src,dst],log,bed)
        self.assertEqual(log[0]["ambience"]["S02"]["samples"],12000)
        self.assertAlmostEqual(np.abs(audio[:84000]).max(),0)
        self.assertAlmostEqual(audio[-4000,0],.001)
        self.assertAlmostEqual(audio[-1,0],0.)
        for bad in (np.zeros((12000,2)),np.full((12000,2),.025),np.full((500,2),.001)):
            with self.assertRaises(ValueError):
                native_audio.room_tone(audio,[src,dst],log,lambda *a:bad)

    @unittest.skipUnless(np is not None,"needs the editing environment")
    def test_assembled_clock_and_sound(self):
        board=cb.draft(self.plan,self.route)
        rh=rhythm.Rhythm.__new__(rhythm.Rhythm)
        rh.media=None
        rh.last=2580
        rh.actions={i:("move",0.,60.) for i in range(300,3001)}
        rh.locks=[(t,"fire",7,13) for t in (800,1120,1135,2350,2580)]+[(1620,"switch",3,6)]
        sources={s["id"]:[dict(label=s["source"],fps=s["fps"],origin=500,
                     path=s["source"],usable=40*s["fps"])] for s in self.plan["shots"]}
        def still(_,item,first,count):
            return np.zeros(count),None
        with patch.object(rhythm,"motion",still):
            report=cutlist.assemble(self.plan,sources,rh,board)
            shot=next(c for c in report["clips"] if c["kind"]=="rotate")
            self.assertEqual(shot["n"],1680)
            self.assertIn(["switch",1620],shot["rhythm"]["events"])
            self.assertEqual(shot["edges"][-1],shot["count"])
            rh.locks.append((1400,"fire",7,13))
            with self.assertRaisesRegex(ValueError,"开火"):
                cutlist.assemble(self.plan,sources,rh,board)


if __name__=="__main__":
    unittest.main()
