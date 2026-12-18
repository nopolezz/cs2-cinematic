"""Offline style transfer and isolation; no personal media required."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import learn
import style_profile as profile
try:
    import numpy as np
    import style_scan as scan
    import style_deep as deep
except ImportError:
    np=None

class Library(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.base=profile.read(profile.BASE)
        self.template=dict(accent="#DA9830",phases=[.12,.18,.27,.94])
        self.custom=dict(name="test",schema="cs2-style/1",rules=[],card=self.template,beats=[.28,.49,.93])
        self.path=self.root/"custom.json"
        self.path.write_text(json.dumps(self.custom),encoding="utf8")

    def test_isolation(self):
        for key in ("..","bad/dir","file:ads","C:\\tmp"," ",".local","CON"):
            with self.assertRaises(ValueError):learn.child(self.root,key)
        with self.assertRaises(ValueError):learn.store_path(learn.setup.ROOT/"nested")
        self.assertEqual(learn.child(self.root,"中文 01"),self.root/"中文 01")

    def test_scopes(self):
        with patch.object(sys,"argv",["learn","feedback","--note","use green","--store",str(self.root),"--name","A"]):
            learn.main()
        line=(self.root/"feedback.jsonl").read_text(encoding="utf8")
        self.assertEqual(json.loads(line)["scope"],"one")
        self.assertNotIn("level",json.loads(line))
        self.assertFalse((self.root/"A").exists())

    def test_merge_is_selective(self):
        p=profile.merge("mix",[(self.base,profile.TOPICS),(self.custom,["title"])])
        self.assertEqual(p["beats"],self.custom["beats"])
        self.assertNotIn("card",p)
        self.assertTrue(any(x["topic"]=="card" for x in p["rules"]))
        self.assertFalse(any(x["topic"]=="title" for x in p["rules"]))
        self.assertNotIn("beats",self.base)
        with self.assertRaises(ValueError):profile.merge("bad",[(self.custom,["direction"])])

    def test_unsafe_params(self):
        for q in ([.11,.1,.3,.96],[.09,.12,.22,1.4],[.1,.2,float('nan'),.9],[True,.12,.29,.98]):
            with self.assertRaises(ValueError):profile.card(dict(self.template,phases=q))
        with self.assertRaises(ValueError):profile.card(dict(self.template,command="x"))
        with self.assertRaises(ValueError):profile.beats([.43,.3,.7])

    def test_override(self):
        args=SimpleNamespace(style=self.path,no_title=False,no_card=False,card_layer=None,card_style="classic",card_color=None)
        report={}
        profile.apply(args,report)
        self.assertEqual(args.card_color,"#DA9830")
        self.assertEqual(report["clutch_beats"],self.custom["beats"])
        args.card_color="#132547"
        profile.apply(args,{})
        self.assertEqual(args.card_color,"#132547")
        args.card_layer="supplied"
        args.no_title=True
        r={}
        profile.apply(args,r)
        self.assertEqual(set(r),{"style_name"})

    @unittest.skipIf(np is None,"NumPy unavailable")
    def test_build_and_escape(self):
        src=self.root/"R01"
        src.mkdir()
        scan.save(src/"scan.json",dict(source=dict(name="<bad>.mp4",sha256="abc",fps=30,height=1080,width=1920),
            samples=2,start=0,end=2,median=[0,80,190,22],rate=5,cuts=[],ribbons=[],sheets=[]))
        rule=dict(topic="direction",when="X",do="<script>",avoid="none",evidence=["R01",1,4])
        notes=dict(name="Test",sources=["R01"],rules=[rule])
        with self.assertRaises(ValueError):learn.assemble(self.root,notes)
        rule["evidence"][2]=2
        p=learn.assemble(self.root,notes)
        self.assertEqual(p["rules"][0]["level"],1)
        page=(self.root/"index.html").read_text(encoding="utf8")
        self.assertNotIn("<script>",page)
        self.assertIn("&lt;bad&gt;",page)
        with self.assertRaises(ValueError):learn.assemble(self.root,notes)

@unittest.skipIf(np is None,"NumPy unavailable")
class Signals(unittest.TestCase):
    def test_motion(self):
        self.assertEqual(scan.transitions([0,3,2,3,45,55,1,0,3,2]),[5])
        self.assertEqual(scan.transitions([0]+[42]*40),[])
        self.assertFalse(scan.clusters([.9,0,.7]))

    def test_dark_plate(self):
        f=np.full((8,108,192,3),47,np.uint8)
        f[2:6,91:100,21:48]=10
        f[2:6,94:97,24:38]=205
        self.assertEqual(scan.clusters(scan.measures(f)[:,4]),[[2,3,4,5]])

    def test_native_events(self):
        t=np.array([0,.03,.06,.12,.14,.19,.23,.28,.31,.34,.37,.45])
        z=np.zeros((len(t),3))
        z[2:10,1]=1
        z[:4,2]=100
        z[9:,2]=100
        self.assertEqual(deep.events(t,z).tolist(),[.06,.14,.34])
        with self.assertRaises(ValueError):deep.events(t,np.zeros_like(z))
