"""Regression tests for title-prefixed nicknames, spray transfers and non-clutch aces."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import capture
import capture_plan
import cutlist
import demo_index
from test_capture import SIM,DRIVE,fixture


class Multi(unittest.TestCase):
    def test_prefixed_nickname(self):
        meta={"roster":[dict(id="1",aliases=["队名 样例选手"])]}
        self.assertEqual(demo_index.select_player(meta,"样例选手")["id"],"1")
        with self.assertRaises(ValueError):
            demo_index.select_player(meta,"例选手")
        meta["roster"].append(dict(id="2",aliases=["另一队 样例选手"]))
        with self.assertRaises(ValueError):
            demo_index.select_player(meta,"样例选手")
        meta["roster"].append(dict(id="3",aliases=["样例选手"]))
        self.assertEqual(demo_index.select_player(meta,"样例选手")["id"],"3")

    @unittest.skipUnless(shutil.which("node"),"needs Node for mock callbacks")
    def test_identity_and_mode(self):
        p=fixture()
        pid="76561198000000007"
        p["player"]=dict(id=pid,name="队名 样例选手",aliases=["队名 样例选手","队名 别名"])
        p["takes"][0]["target"]=p["shots"][0]["target"]=pid
        data=capture.job(p,"S01")
        js=capture.script(data,dict(enter="",leave=""),Path("C:/test/shot"),"TEST")
        for name,steam,ok in [("队名 别名","",True),("匿名",pid,True),("队名 样例选手","76561198000000008",False)]:
            stub=SIM.replace('a";quit',name).replace("mode=2","mode=4").replace('if(x==="spec_mode 4")',
              'if(x.includes("spec_mode 2"))mode=2;if(x==="spec_mode 4")')
            if steam:
                stub=stub.replace("const player={","const player={getSteamId:()=>BigInt('"+steam+"'),")
            cmds,_=json.loads(subprocess.check_output(["node","-"],input=(stub+js+DRIVE).encode(),timeout=10))
            self.assertEqual("mirv_streams record start" in cmds,ok)
            self.assertEqual(cmds[-1],"quit")

    def test_same_take(self):
        a=dict(id="S01",kind="pov",in_tick=900,out_tick=1064,event_tick=1000,
               kill_ticks=[1000],protect_cut=[992,1015])
        b=dict(id="S02",kind="pov",in_tick=1057,out_tick=1217,event_tick=1153,
               kill_ticks=[1153],protect_cut=[1145,1168])
        src={"S01":[dict(path="one")],"S02":[dict(path="one")]}
        cuts=[cutlist.desired(x,lambda y:True,[a,b],src) for x in [a,b]]
        self.assertEqual(cuts[0][1],cuts[1][0])
        src["S02"][0]["path"]="two"
        self.assertLessEqual(cutlist.desired(a,lambda y:True,[a,b],src)[1],1065)

    @unittest.skipUnless(os.environ.get("CS2_TEST_ACE"),"optional private non-clutch sample")
    def test_ace(self):
        parser,meta=demo_index.inspect_demo(Path(os.environ["CS2_TEST_ACE"]))
        r,pid=next((r,p) for r in meta["rounds"] for p,num in r["kills"].items()
                   if num==5 and r["events"][-1]["tick"]==r["end"])
        p=capture_plan.build(parser,meta,r["round"],pid)
        self.assertIsNone(p["clutch"])
        self.assertTrue(any(s["kind"]=="switch" for s in p["shots"]))
        self.assertTrue(any(s["kind"]=="reverse" for s in p["shots"]))
        self.assertTrue(any(t["end_tick"]>r["end"] for t in p["takes"]))
        src={}
        for t in p["takes"]:
            task=capture.job(p,t["id"])
            for sid in t["shots"]:
                src[sid]=[dict(path=t["id"],label=t["id"],origin=task["begin"],fps=task["fps"],
                               usable=round((task["end"]-task["begin"])*task["fps"]/64))]
        result=cutlist.assemble(p,src)
        self.assertEqual([v["kind"] for v in result["overlays"]],["multikill","card"])
        self.assertEqual(result["overlays"][0]["text"],"5K")
        self.assertEqual(len(result["kills"]),5)
        self.assertGreater(result["frames"]-max(result["kills"].values()),30)
