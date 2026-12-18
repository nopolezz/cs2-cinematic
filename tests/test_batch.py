import copy
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
import zlib

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
from test_capture import fixture
import batch
import navmesh
import director


def plan():
    p=fixture(True)
    p.update(round=1,map="sample")
    row=p["shots"][0]
    row.update(title="<img src=bad>",focus=None,tracks=[dict(id="7",points=[
        dict(tick=t,alive=True,xyz=[t-500,0,0],yaw=0,duck=0) for t in (500,532,564)])])
    p["shots"].append(dict(row,id="S02",source="T02",kind="finish"))
    p["takes"].append(dict(p["takes"][0],id="T02",shots=["S02"],kind="finish"))
    return p


class Mesh(unittest.TestCase):
    def test_heights(self):
        f=navmesh.Floor([[(0,0,0),(0,200,10),(200,0,0)]])
        self.assertTrue(f.support((50,50,70)))
        self.assertFalse(f.support((180,100,10)))
        self.assertFalse(f.support((50,50,-30)))
        self.assertFalse(f.support((50,50,200)))

    def test_embedded_and_checksum(self):
        with tempfile.TemporaryDirectory() as td:
            file=Path(td)/"sample.vpk"
            raw=b"sample payload"
            tree=b"nav\0maps\0sample\0"+struct.pack("<IHHIIH",zlib.crc32(raw),0,32767,0,len(raw),65535)+b"\0\0\0"
            header=struct.pack("<7I",0x55aa1234,2,len(tree),len(raw),0,0,0)
            file.write_bytes(header+tree+raw)
            self.assertEqual(navmesh.embedded(file,"sample"),raw)
            file.write_bytes(header+tree+raw[::-1])
            with self.assertRaises(ValueError):
                navmesh.embedded(file,"sample")

    def test_bad_path(self):
        self.assertIsNone(navmesh.load(Path("."),"../sample")[0])
        with self.assertRaises((struct.error,ValueError)):
            list(navmesh.polygons(b"fake"))


class Batch(unittest.TestCase):
    def setUp(self):
        self.p=plan()
        self.jobs=batch.prepare(self.p,None,None)
        self.r=dict(schema="cs2-batch/1",signature=batch.signature(self.p,self.jobs),
                    map="demo",round=1,sha256=self.p["sha256"],navigation="test",jobs=self.jobs,live=False,estimate=1)

    def test_dry_selection(self):
        self.assertEqual([e["id"] for e in self.jobs],["T01","T02"])
        for ids in [["S01","T01"],["S01","S01"],["S04"]]:
            with self.assertRaises(ValueError):
                batch.prepare(self.p,ids,None)
        with self.assertRaises(ValueError):
            batch.main(["plan","demo","--record"])

    def test_hud(self):
        self.p["objectives"]=[dict(kind="bomb_begindefuse",tick=370)]
        self.assertEqual(batch.capture.job(self.p,"S02")["seek"],130)
        frame=bytearray(320*180*3)
        self.assertFalse(batch.capture.panel_present(frame))
        for y in range(105,126):
            i=(320*y+118)*3
            frame[i:i+84*3]=bytes([70,135,40])*84
        self.assertTrue(batch.capture.panel_present(frame))
        self.assertFalse(batch.capture.panel_present(bytes([40,150,40])*(320*180)))

    def test_camera(self):
        entry=self.jobs[0]
        self.assertIn("无导航数据",entry["camera"]["warnings"])
        self.assertEqual(len(entry["camera"]["backups"]),2)
        self.assertEqual(entry["camera"]["options"],13)
        self.assertIn("&lt;img",batch.page(self.r))
        self.assertNotIn("<img",batch.page(self.r))

    def test_score(self):
        s=self.p["shots"][0]
        rows=director.track(s,"7")
        f=navmesh.Floor([[(-120,-500,0),(600,-500,0),(600,500,0),(-120,500,0)]])
        pick=director.rank(s,f)
        self.assertEqual(pick["selected"]["metrics"]["unsupported"],0)
        self.assertEqual(pick["selected"]["metrics"]["off_center"],0)
        self.assertGreater(pick["original"]["cost"],pick["selected"]["metrics"]["cost"])
        rows[-1]["duck"]=1
        self.assertEqual(director.sample(rows,548)[1],.5)

    def test_resume(self):
        prev=copy.deepcopy(self.r)
        prev["jobs"][0].update(state="done",result={"folder":"T01-CINE123456789abc"})
        with patch.object(batch,"verify_result",return_value=prev["jobs"][0]["result"]):
            batch.resume(Path("."),prev,self.r)
        self.assertEqual(self.jobs[0]["state"],"done")
        with patch.object(batch,"verify_result",return_value={}):
            with self.assertRaises(ValueError):
                batch.resume(Path("."),prev,self.r)
        prev["jobs"][0]["state"]="running"
        with self.assertRaises(ValueError):
            batch.resume(Path("."),prev,self.r)
        prev["signature"]="fake"
        with self.assertRaises(ValueError):
            batch.resume(Path("."),prev,self.r)

    def simulate(self,problem):
        profile=Mock()
        profile.status.return_value={"pending":False}
        profile.current.side_effect=[1,1,2 if problem else 1,1,1]
        args=SimpleNamespace(plan="p",demo="d")
        with (tempfile.TemporaryDirectory() as td,patch.object(batch.guard,"game_closed"),
              patch.object(batch.guard,"active_user",return_value=7),
              patch.object(batch.guard,"launch_digest",return_value="ok"),
              patch.object(batch.capture,"capture") as call,patch.object(batch,"verify_result",
              return_value=dict(folder="T01-CINE123456789abc",frames=100,usable=100))):
            if problem:
                with self.assertRaises(ValueError):
                    batch.execute(args,Path(td),self.r,profile,"7")
                self.assertEqual(call.call_count,1)
                self.assertEqual([j["state"] for j in self.jobs],["stopped","queued"])
            else:
                batch.execute(args,Path(td),self.r,profile,"7")
                self.assertEqual([c.args[0].shot for c in call.call_args_list],["T01","T02"])
                self.assertTrue(all(j["state"]=="done" for j in self.jobs))

    def test_stop(self):
        self.simulate(True)

    def test_success(self):
        self.simulate(False)
