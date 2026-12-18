from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import cutlist as ed


def fixture():
    rows=[]
    sources={}
    def shot(kind,t,a,b,**kw):
        sid="S%02d"%(len(rows)+1)
        rows.append(dict(id=sid,kind=kind,title=kind,event_tick=t,in_tick=a,out_tick=b,**kw))
        rate=480 if kind=="pov" else 240
        sources[sid]=[dict(origin=a,fps=rate,usable=int((b+1-a)*rate/64),path="test",label=sid)]
    shot("clutch",900,880,1030)
    shot("identity",1040,1031,1150)
    shot("shoulder",1210,1151,1240)
    shot("pov",1210,1150,1260,kill_ticks=[1210],protect_cut=[1202,1225])
    shot("runner",1240,1220,1298,before_hit=1310)
    shot("pov",1310,1214,1390,kill_ticks=[1310,1316],protect_cut=[1302,1331])
    shot("pov",1450,1430,1500)
    shot("objective",1450,1430,1500)
    shot("finish",1610,1506,1610)
    return dict(schema="cs2-capture-plan/1",sha256="0"*64,round=4,card="Player",tick_rate=64,
                highlights=dict(clutch_state="1v3"),
                kills=[{"tick":t} for t in [1210,1310,1316]],shots=rows),sources


class Editing(unittest.TestCase):
    def test_spray(self):
        edit=ed.assemble(*fixture())
        spray=next(s for s in edit["clips"] if s["shot"]=="S06")
        self.assertEqual(spray["hits"],[1310,1316])
        self.assertGreaterEqual(edit["kills"][1310],spray["a"])
        self.assertLess(edit["kills"][1316],spray["b"])
        self.assertLess(edit["kills"][1310],edit["kills"][1316])
        self.assertNotIn("S07",[c["shot"] for c in edit["clips"]])
        self.assertEqual(sum(c["n"] for c in edit["clips"]),edit["frames"])

    def test_missing(self):
        p,s=fixture()
        del s["S06"]
        with self.assertRaisesRegex(ValueError,"1310"):
            ed.assemble(p,s)

    def test_trimmed(self):
        p,s=fixture()
        s["S06"][0]["origin"]=1310
        with self.assertRaisesRegex(ValueError,"保护区间"):
            ed.assemble(p,s)

    def test_backup_angle(self):
        p,s=fixture()
        del s["S04"]
        cuts=ed.assemble(p,s)["clips"]
        self.assertEqual(next(c for c in cuts if c["hits"])["kind"],"shoulder")

    def test_title(self):
        for n in range(1,6):
            p,s=fixture()
            p["highlights"]["clutch_state"]="1v"+str(n)
            title,card=ed.assemble(p,s)["overlays"]
            self.assertEqual(title["text"],"1v"+str(n))
            self.assertLessEqual(title["start"]+title["n"],card["start"])
            self.assertEqual(card["text"],"Player")

    def test_without_clutch(self):
        p,s=fixture()
        p["highlights"]["clutch_state"]=None
        self.assertEqual([v["kind"] for v in ed.assemble(p,s)["overlays"]],["card"])

    def test_edges(self):
        for rate in (240,480):
            for count in (47,203,2167):
                for kind in ("runner","pov","rotate","finish","identity","flash_low"):
                    edges=ed.speed_curve(count,rate,kind,[int(count*.32)],True)
                    self.assertEqual(edges[0],0)
                    self.assertEqual(edges[-1],count)
                    self.assertTrue(all(.999999<=b-a<14 for a,b in zip(edges,edges[1:])))
                    self.assertLessEqual(len(edges)-1,count)

    def test_original_audio(self):
        try:
            import numpy as np
            from render_edit import stretch
        except ImportError:
            self.skipTest("Requires project parser Python")
        pcm=np.ones((9600,2),dtype="float32")*.3
        edges=np.array(ed.speed_curve(48,240,"pov",[20],True))*200
        n=400*(len(edges)-1)
        out=stretch(pcm,edges,n)
        self.assertEqual(out.shape,(n,2))
        self.assertTrue(np.isfinite(out).all())
        self.assertGreater(np.mean(out),.2)
