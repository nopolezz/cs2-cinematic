"""No game or private Demo required. Optional real-data checks use CS2_TEST_DEMO."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import demo_index as ix
import capture_plan as story
import plan_view
import demo

def who(n,team=2):
    return {"id":str(n),"name":"player"+str(n),"team":team}

def death(t,n):
    return {"kind":"player_death","tick":t,"actor":who(n),"attacker":who(1,3),"weapon":"rifle"}

class Timeline:
    team=3
    rate=64
    ticks=list(range(100,2001))
    groups={str(n):None for n in range(1,12)}
    def __init__(self,*args):
        pass
    def at(self,s):
        return min(2000,max(100,round(s*self.rate)))
    def time(self,t):
        return t/self.rate
    def clutch(self):
        return {"tick":200,"opponents":3}
    def sample(self,pid,t):
        return {"tick":t,"xyz":[float(t*2),float(pid),60.0],"yaw":90,"pitch":0,"alive":True}

class Planner(unittest.TestCase):
    def setUp(self):
        self.meta={"roster":[{"id":"1","name":"Example","aliases":["Example","Old"]}],
                   "map":"example","demo":"<injected>.dem","sha256":"a"*64,"notes":[],
                   "rounds":[{"round":7,"start":100,"end":2000,"plant":None,
                              "winner":"CT","reason":"t_killed","kills":{"1":3},"events":[death(550,2),death(800,3),death(806,4)]}]}
    def plan(self,**kw):
        with patch.object(story,"RoundTrack",Timeline):
            return story.build(None,self.meta,7,"EXAMPLE",**kw)

    def test_identity_and_collision(self):
        self.assertEqual(ix.select_player(self.meta," old ")["id"],"1")
        self.meta["roster"].append({"id":"2","aliases":["EXAMPLE"]})
        with self.assertRaises(ValueError):
            ix.select_player(self.meta,"Example")
        self.assertEqual(ix.select_player(self.meta,"2")["id"],"2")

    def test_ignore_teamkill_and_suicide(self):
        e=death(75,2)
        self.assertTrue(ix.enemy_kill(e))
        e["actor"]=who(3,3)
        self.assertFalse(ix.enemy_kill(e))
        e["actor"]=who(1)
        self.assertFalse(ix.enemy_kill(e))
        e["actor"]={}
        self.assertFalse(ix.enemy_kill(e))

    def test_incomplete_and_warmup(self):
        freeze=[{"tick":t,"total_rounds_played":0,ix.WARM:w} for t,w in [(1,True),(4,False),(8,False)]]
        rounds,notes=ix.make_rounds(freeze,[{"tick":30,"total_rounds_played":1}],[])
        self.assertEqual(len(notes),1)
        self.assertEqual([r["start"] for r in rounds],[8])

    def test_replayed_round(self):
        self.meta["rounds"].append(dict(self.meta["rounds"][0],start=30))
        with self.assertRaises(ValueError):
            ix.select_round(self.meta,7)
        self.assertEqual(ix.select_round(self.meta,7,100)["start"],100)

    def test_malformed_demo_and_time(self):
        with tempfile.TemporaryDirectory() as f:
            src=Path(f)/"bad.dem"
            src.write_bytes(b"bad")
            with self.assertRaises(ValueError):
                ix.fingerprint(src)
        for bad in ["9:60","100","-1:20","00:09;quit"]:
            with self.assertRaises(ValueError):
                ix.seconds(bad)

    def test_two_flashes_and_self_blind(self):
        def flash(t,n,owner):
            return {"kind":"flashbang_detonate","actor":owner,"tick":t,"entityid":n}
        def blind(t,n,target):
            return {"kind":"player_blind","attacker":who(1,3),"actor":target,"tick":t,"entityid":n,"seconds":1.2}
        events=[flash(600,21,who(1,3)),flash(601,23,who(2)),
                blind(600,21,who(1,3)),blind(601,23,who(3)),blind(600,21,who(4))]
        result=story.flash_links(events,"1",Timeline())
        self.assertEqual(len(result),1)
        self.assertEqual([v["id"] for v in result[0]["victims"]],["4"])

    def test_shots_have_sources_and_kills_covered(self):
        p=self.plan()
        self.assertEqual(p["highlights"]["clutch_state"],"1v3")
        self.assertEqual(p["highlights"]["multikill"],"3K")
        self.assertTrue(p["highlights"]["round_won"])
        pov=[s for s in p["shots"] if s["kind"]=="pov"]
        self.assertEqual(pov[-1]["kill_ticks"],[800,806])
        self.assertTrue(any(s["kind"]=="runner" and s["out_tick"]<800 for s in p["shots"]))
        for s in p["shots"]:
            src=next(v for v in p["takes"] if s["source"]==v["id"])
            self.assertTrue(100<=src["pre_roll_tick"]<=src["start_tick"]<=s["in_tick"]<=s["event_tick"]<=s["out_tick"]<=src["end_tick"]<=2000)
            if s["kind"]!="pov":
                self.assertTrue(s["camera"]["check_visibility"])
                self.assertEqual(len(s["camera"]["keys"]),3)
        self.assertLess(len(p["takes"]),len(p["shots"]))

    def test_no_kill_fallback(self):
        self.meta["rounds"][0]["events"]=[]
        p=self.plan()
        self.assertEqual(p["kills"],[])
        self.assertEqual(p["required"]["takes"],1)

    def test_offline_output_escape_and_repeat(self):
        p=self.plan(card="<script>alert(1)</script>")
        with tempfile.TemporaryDirectory() as local:
            a=demo.save(Path(local),self.meta,p)
            b=demo.save(Path(local),self.meta,p)
            self.assertNotEqual(a,b)
            self.assertNotIn("<script>",(a/"plan.html").read_text(encoding="utf8"))
            self.assertEqual(json.loads((b/"plan.json").read_text(encoding="utf8"))["status"],"offline_plan_only")

    @unittest.skipUnless(os.environ.get("CS2_TEST_DEMO"),"optional local match")
    def test_match(self):
        parser,meta=ix.inspect_demo(Path(os.environ["CS2_TEST_DEMO"]))
        n,pid,r=max((count,pid,row["round"]) for row in meta["rounds"] for pid,count in row["kills"].items())
        plan=story.build(parser,meta,r,pid)
        self.assertEqual(len(plan["kills"]),n)
        self.assertTrue(all(any(t["kind"]=="pov" and t["start_tick"]<=k["tick"]<=t["end_tick"]
                                for t in plan["takes"]) for k in plan["kills"]))

if __name__=="__main__":
    unittest.main()
