"""Replay and flight planning without any game, private match or capture files."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import capture_plan
import demo
import storyboard


class Track:
    rate=64
    team=3
    ticks=range(500,3001)
    groups={str(i):None for i in range(1,7)}

    def __init__(self,*args):
        pass

    def time(self,tick):
        return tick/self.rate

    def at(self,seconds):
        return round(seconds*self.rate)

    def clutch(self):
        return None

    def sample(self,pid,t):
        return dict(tick=t,xyz=[float(t),float(pid)*100,1.],yaw=12.,pitch=-1.,alive=True)


class Coverage(unittest.TestCase):
    def plan(self,track=Track,**options):
        def actor(n,team):
            return dict(id=str(n),name="Player"+str(n),team=team)
        kills=[dict(kind="player_death",tick=t,actor=actor(i,2),attacker=actor(1,3),weapon="ak47")
               for i,t in enumerate([800,1120,1135,2580],2)]
        row=dict(round=1,start=500,end=3000,winner="CT",reason="t_killed",events=kills)
        meta=dict(map="test",sha256="a"*64,demo="sample.dem",rounds=[row],
                  roster=[dict(id="1",name="Player1",aliases=["Player1"])])
        shots=[SimpleNamespace(tick=t,user_steamid=u,weapon=w)
               for t,u,w in [(2500,1,"weapon_ak47"),(1200,1,"weapon_flashbang"),
                              (1280,2,"weapon_mac10"),(1900,1,"knife"),(2350,1,"weapon_ak47")]]
        parser=SimpleNamespace(parse_event=lambda kind:SimpleNamespace(itertuples=lambda:shots))
        with patch.object(capture_plan,"RoundTrack",track):
            return capture_plan.build(parser,meta,1,"1",**options)

    def test_cli(self):
        args=demo.arguments(["sample.dem","--player","Player1","--round","1",
                             "--replay","1","3","--flight-after","3"])
        self.assertEqual((args.replay,args.flight_after),([1,3],3))
        with redirect_stderr(StringIO()),self.assertRaises(SystemExit):
            demo.arguments(["sample.dem","--flight-after","3"])

    def test_default_unchanged(self):
        plan=self.plan()
        self.assertEqual(plan,self.plan(replay=None,flight_after=None))
        self.assertFalse(any("coverage" in s for s in plan["shots"]))
        self.assertEqual([s["kill_ticks"] for s in plan["shots"] if "kill_ticks" in s],
                         [[800],[1120,1135],[2580]])

    def test_candidates_and_join(self):
        plan=self.plan(replay=[1,3],flight_after=3)
        storyboard.check(plan,storyboard.build(plan))
        extras={s["coverage"]:s for s in plan["shots"] if "coverage" in s}
        replay,bridge,flight=[extras[k] for k in ("replay","bridge","flight")]
        before,after=[s for s in plan["shots"] if s.get("kill_ticks")]
        self.assertEqual(before["kill_ticks"],replay["replay_ticks"])
        self.assertEqual(after["kill_ticks"],[2580])
        self.assertEqual(replay["kind"],"reverse")
        self.assertEqual([p["id"] for p in replay["tracks"]],["1","2","3","4"])
        self.assertTrue(replay["in_tick"]<800<1135<replay["out_tick"])
        self.assertEqual(replay["out_tick"]+1,bridge["in_tick"])
        self.assertEqual(bridge["source"],before["source"])
        self.assertEqual(bridge["out_tick"]+1,flight["in_tick"])
        self.assertEqual((flight["kind"],flight["fps"],flight["target"],flight["focus"]),
                         ("rotate",480,"1","5"))
        self.assertEqual(flight["out_tick"],2350-75)
        self.assertLessEqual(after["in_tick"],flight["out_tick"])
        for part in flight["tracks"]:
            self.assertEqual([p["tick"] for p in part["points"]],
                             list(range(flight["in_tick"],flight["out_tick"]+1)))
        for s in extras.values():
            self.assertNotIn("kill_ticks",s)
            self.assertEqual(s["priority"],"B")
            src=next(t for t in plan["takes"] if t["id"]==s["source"])
            self.assertIn(s["id"],src["shots"])
            self.assertTrue(src["start_tick"]<=s["in_tick"]<s["out_tick"]<=src["end_tick"])

    def test_independent(self):
        for options,expected in [({"replay":(2,3)},["replay"]),({"flight_after":3},["flight"])]:
            plan=self.plan(**options)
            self.assertEqual([s["coverage"] for s in plan["shots"] if "coverage" in s],expected)
            storyboard.check(plan,storyboard.build(plan))

    def test_invalid(self):
        for replay,flight in [([1,2],None),([3,4],None),([1,1],None),([0,4],None),
                              ([1,5],None),([1,4],3),(None,0),(None,1),(None,2),(None,4)]:
            with self.subTest(replay=replay,flight=flight),self.assertRaises(ValueError):
                self.plan(replay=replay,flight_after=flight)

    def test_missing_endpoint(self):
        class Missing(Track):
            def sample(self,pid,t):
                if pid!="5" or t!=2275:
                    return super().sample(pid,t)
        with self.assertRaisesRegex(ValueError,"存活轨迹"):
            self.plan(track=Missing,flight_after=3)


if __name__=="__main__":
    unittest.main()
