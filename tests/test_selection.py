"""E1-E3 tests with disposable state and local numeric fixtures only."""
from pathlib import Path
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import edit
import selection_store as db
import take_selection as ts
import selection_policy as policy


class Revisions(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)/"state"
        self.store=db.Store(self.folder,"unit")
        self.a=dict(key="unit",timeline=dict(source="A",edges=[0,2,4],audio=7,card=18))
        self.b=dict(key="unit",timeline=dict(source="B",edges=[0,1,4],audio=9,card=17))
        self.ok=lambda _:True
        self.st=self.store.update(None,self.a,{},self.ok,action="init")

    def test_multiple_undo(self):
        b=self.store.update(self.st["head"],self.b,{},self.ok)
        c=self.store.update(b["head"],dict(self.b,protected=["S01"]),{},self.ok)
        first=self.store.update(c["head"],None,{},self.ok,action="rollback")
        self.assertEqual(self.store.current()[1],self.b)
        second=self.store.update(first["head"],None,{},self.ok,action="rollback")
        self.assertEqual(self.store.current()[1],self.a)
        self.assertEqual(second["active"],self.st["active"])
        with self.assertRaises(ValueError):
            self.store.update(second["head"],None,{},self.ok,action="rollback")

    def test_abort_false(self):
        with self.assertRaises(ValueError):
            self.store.update(self.st["head"],self.b,{},lambda s:False)
        a,snap=self.store.current()
        self.assertEqual(snap,self.a)
        self.assertEqual(db.sb.read(self.folder/a["head"]/"history.json")["action"],"aborted")

    def test_crash(self):
        def crash(s):
            raise SystemExit(3)
        with self.assertRaises(SystemExit):
            self.store.update(self.st["head"],self.b,{},crash)
        self.assertTrue(db.sb.read(self.store.pointer)["pending"])
        a,snap=db.Store(self.folder,"unit").current()
        self.assertIsNone(a["pending"])
        self.assertEqual(snap,self.a)
        self.assertEqual(db.sb.read(self.folder/a["head"]/"history.json")["action"],"recovered")

    def test_disk_full_after_intent(self):
        original=db.put
        def fail(path,obj):
            if path.name=="selection.json" and obj["pending"]:
                return original(path,obj)
            raise OSError("disk full")
        with patch("selection_store.put",side_effect=fail),self.assertRaises(OSError):
            self.store.update(self.st["head"],self.b,{},self.ok)
        self.assertEqual(self.store.current()[1],self.a)

    def test_old_version_unavailable(self):
        b=self.store.update(self.st["head"],self.b,{},self.ok)
        with self.assertRaises(FileNotFoundError):
            self.store.update(b["head"],None,{},lambda _:(_ for _ in ()).throw(FileNotFoundError()),action="rollback")
        self.assertEqual(self.store.current()[1],self.b)

    def test_no_stale_promotion(self):
        decision=self.store.update(self.st["head"],None,dict(action="propose"),self.ok,action="recommend")
        self.assertEqual(decision["active"],self.st["active"])
        with self.assertRaisesRegex(ValueError,"已变化"):
            self.store.update(self.st["head"],self.b,{},self.ok)

    def test_lock(self):
        with db.exclusive(self.folder/"writer.lock"):
            with self.assertRaisesRegex(ValueError,"正在使用"):
                self.store.current()

    def test_corrupt_snapshot(self):
        (self.folder/self.st["active"]["id"]/"snapshot.json").write_text("{}",encoding="utf8")
        with self.assertRaises((KeyError,ValueError)):
            self.store.current()

    def test_corrupt_index(self):
        data=db.sb.read(self.store.pointer)
        data["active"]=None
        db.put(self.store.pointer,data)
        with self.assertRaises(ValueError):
            self.store.current()

    def test_scoped(self):
        a=ts.registry(self.folder,dict(round=1),dict(digest="b"),"run")
        b=ts.registry(self.folder,dict(round=1),dict(digest="b"))
        self.assertNotEqual(a.root,b.root)
        with self.assertRaises(ValueError):
            ts.registry(self.folder,{},dict(digest="b"),"../bad")

    def test_newer_does_not_win(self):
        takes=self.folder/"takes"
        takes.mkdir()
        p=dict(shots=[dict(id="S01",in_tick=1,out_tick=32,kind="finish")],takes=[],
               sha256="demo",player=dict(name="x",id="player"))
        rec=dict(selection="S01",sha256="demo",preview=True,config=dict(exact=True),
                 job=dict(name="x",begin=1,end=33,fps=240,keys=[1]),source=dict(frames=120),
                 events=["START 1"],usable_source_frames=120)
        names=["S01-CINE"+"a"*12,"S01-CINE"+"b"*12]
        for i,name in enumerate(names):
            d=takes/name
            (d/"raw"/"take0000").mkdir(parents=True)
            f=d/"capture.json"
            f.write_text(json.dumps(rec),encoding="utf8")
            os.utime(f,(1600000000+i,1600000000+i))
        pinned=ts.pins(dict(clips=[dict(shot="S01",legacy=False,source=names[0])]))
        with patch("edit.probe_source",return_value=dict(fps=240,usable=120)):
            self.assertEqual(edit.collect(p,self.folder,None)["S01"][0]["label"],names[1])
            self.assertEqual(edit.collect(p,self.folder,None,pinned=pinned)["S01"][0]["label"],names[0])
            self.assertNotIn("S01",edit.collect(p,self.folder,None,pinned={"S01":"absent"}))

    def test_legacy_multipiece(self):
        clips=[dict(legacy=True,source=n,shot="S01") for n in ("a","b","a")]
        self.assertEqual(ts.pins(dict(clips=clips)),{"S01":None})

    def test_media_integrity(self):
        a=dict(legacy=True,source="a",shot="S01",first=0,count=80,fps=240,origin=0,
               lo=0,hi=20,path=str(self.folder))
        sources={"S01":[dict(a,label="a",usable=100)]}
        for name in ("video.mp4","audio.wav"):
            (self.folder/name).write_bytes(b"example")
        t=dict(clips=[a])
        snap=dict(timeline=t,media=ts.inventory(t,sources,self.folder))
        self.assertTrue(ts.check_media(snap,self.folder,sources))
        (self.folder/"audio.wav").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"固定素材"):
            ts.check_media(snap,self.folder,sources)
        with self.assertRaisesRegex(ValueError,"不可用"):
            ts.check_media(snap,self.folder,{})


class Decision(unittest.TestCase):
    def setUp(self):
        self.a=dict(keys_digest="same",count=90,fps=240)
        self.b=dict(self.a,camera="match",qc=dict(status="pass",issues=[]),events=[])
        risk=dict(audio=0,motion=0,framing=0,quality=0,subject=0)
        self.row=dict(results=[dict(blocked=["panel"],risk={}),dict(blocked=[],risk=risk)],
                      common_weight=90,delta=dict(quality=-90),status="block_a")
        self.d=dict(kind="finish",locks=["近景"])

    def outcome(self,locked=False,shared=False):
        return policy.classify(self.a,self.b,self.row,self.d,locked,shared)[0]

    def test_fixed_panel(self):
        self.assertEqual(self.outcome(),"propose")
        self.b.update(camera="different")
        self.assertEqual(self.outcome(),"propose")
        self.b["keys_digest"]="different"
        self.assertEqual(self.outcome(),"check")

    def test_hard_veto(self):
        self.row["results"][1]["blocked"]=["camera"]
        self.assertEqual(self.outcome(),"reject")

    def test_new_risk(self):
        self.row["delta"]["motion"]=.01
        self.assertEqual(self.outcome(),"check")

    def test_normal_original(self):
        self.row.update(status="risk_a")
        self.row["results"][0]["blocked"]=[]
        self.assertNotEqual(self.outcome(),"propose")

    def test_protection(self):
        self.assertEqual(self.outcome(locked=True),"locked")
        self.assertEqual(self.outcome(shared=True),"check")
        self.d["protection"]=dict(ticks=[1])
        self.assertEqual(self.outcome(),"check")
        self.d=dict(kind="pov")
        self.assertEqual(self.outcome(),"check")

    def test_unavailable_evidence(self):
        self.b["events"]=[dict(level="uncertain",kind="occlusion")]
        self.assertEqual(self.outcome(),"check")
        self.b["events"]=[]
        self.row["results"][1]["risk"]["subject"]=None
        self.assertEqual(self.outcome(),"check")
