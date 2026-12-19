"""02-A. Numeric tests only, no recording backend or user configuration."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import numpy as np
import edit
import source_metrics as sm
import source_qc as qc
import source_qc_view as view


def fixture(rate=240):
    v=dict(mad=np.ones(rate),luma=np.full(rate,110.),dark=np.zeros(rate),hud=np.zeros((24,4,12),bool),
           bright=np.zeros(rate),panel=np.zeros(rate,bool),frame=np.arange(0,rate,rate//24),
           gradient=np.full(24,5.),sharp=np.full(24,300.),chroma=np.full(24,14.))
    t=np.arange(44100)/44100
    pcm=np.repeat((.05*np.sin(880*np.pi*t))[:,None],2,axis=1)
    return dict(video=v,audio=sm.pcm_stats(pcm,44100),samples=44100,audio_rate=44100,
                fps=rate,total=rate,offset=0,breaks=[])


def results(m,kind="pov",start=0,end=None,flash=()):
    return {item["code"]:item["severity"] for item in
            qc.evaluate(m,start,end or m["total"],kind,flash)["issues"]}


class Sources(unittest.TestCase):
    def test_decode_shape_and_across_blocks(self):
        a=np.full((48,86400),128,np.uint8)
        b=a[:3].copy()
        b[0,:57600]=175
        v,prev=sm.frame_stats(a,0,480,None)
        w,_=sm.frame_stats(b,48,480,prev)
        self.assertEqual(v["frame"].tolist(),[0,20,40])
        self.assertEqual(w["mad"].tolist(),[47,47,0])
        self.assertEqual(w["frame"].size,0)

    def test_screen_panel_geometry_and_false_positives(self):
        y=np.full((3,180,320),95,np.uint8)
        u=np.full((3,90,160),128,np.uint8)
        v=u.copy()
        y[:2,110:112,135:170]=217
        u[0]=96
        v[0]=105
        u[1:,53:62,60:100]=96
        v[1:,53:62,60:100]=105
        self.assertEqual(sm.panels(y,u,v).tolist(),[False,True,False])
        m=fixture()
        m["video"]["panel"][:60]=True
        self.assertEqual(results(m,"finish"),{"panel":"error"})
        self.assertEqual(results(m,"pov"),{"panel":"review"})
        self.assertFalse(results(m,"finish",60))

    def test_dark_text_panel_not_killfeed(self):
        m=fixture()
        y=np.full((24,180,320),100,np.uint8)
        y[:,:26,216:]=32
        y[:,12:17,220::3]=220
        m["video"]["hud"]=sm.hud_tiles(y)
        self.assertFalse(results(m))
        y[:,136:156,64:256]=45
        y[:,140:146,65:256:5]=220
        m["video"]["hud"]=sm.hud_tiles(y)
        self.assertEqual(results(m),dict(hud="review"))

    def test_black_and_deliberate_fade(self):
        m=fixture()
        v=m["video"]
        v["dark"][:]=1
        v["luma"][:]=16
        v["mad"][:]=0
        self.assertEqual(results(m,"finish"),dict(black="error"))
        v["dark"][:210]=0
        v["luma"][:210]=np.linspace(170,16,210)
        v["mad"][:210]=1
        self.assertEqual(results(m,"finish"),dict(black="context"))
        self.assertEqual(results(m,"runner"),dict(black="review"))

    def test_white_protection_is_local(self):
        m=fixture()
        v=m["video"]
        v["luma"][20:130]=235
        v["bright"][20:130]=1
        v["mad"][21:130]=0
        self.assertEqual(results(m,"flash_low"),dict(white="context"))
        self.assertEqual(results(m,"runner"),dict(white="error"))
        self.assertEqual(results(m,"pov"),dict(white="review"))
        plan=dict(player=dict(id="A"),flashes=[dict(tick=64,victims=[dict(id="A",seconds=.7)])])
        c=dict(kind="pov",origin=64,fps=240)
        self.assertEqual(results(m,flash=qc.flash_ranges(plan,c)),dict(white="context"))
        plan["player"]["id"]="B"
        self.assertEqual(qc.flash_ranges(plan,c),[])

    def test_freeze_and_aim_hold(self):
        for fps in (240,480):
            m=fixture(fps)
            self.assertFalse(results(m))
            m["video"]["mad"][:fps//2]=.02
            self.assertEqual(results(m),{"hold":"context"})
            m["video"]["mad"][:]=0
            self.assertEqual(results(m),{"freeze":"error"})

    def test_jump_does_not_leak_in_from_previous_frame(self):
        m=fixture()
        m["video"]["mad"][100]=50.
        self.assertEqual(results(m),{"jump":"review"})
        self.assertFalse(results(m,start=100))
        self.assertFalse(results(m,end=100))
        m["breaks"]=[112]
        self.assertEqual(results(m,start=100),{"pts":"error"})

    def test_softness_persistence_and_fast_pan(self):
        m=fixture()
        v=m["video"]
        v["sharp"][:4]=8
        v["gradient"][:4]=1
        self.assertFalse(results(m))
        v["sharp"][4:10]=8
        v["gradient"][4:10]=1
        self.assertEqual(results(m),dict(soft="review"))
        v["mad"][:]=8
        self.assertEqual(results(m),dict(soft="context"))

    def test_audio_silence_and_clipping(self):
        for hz in (44100,48000):
            m=fixture()
            pcm=np.zeros((hz,2),float)
            m.update(audio_rate=hz,samples=hz,audio=sm.pcm_stats(pcm,hz))
            self.assertEqual(results(m)["empty"],"error")
            pcm[:hz//4,:]=.08
            pcm[100:160,1]=1
            m["audio"]=sm.pcm_stats(pcm,hz)
            self.assertEqual(results(m),dict(clip="review",silent="review"))
            m["samples"]+=hz
            self.assertEqual(results(m)["length"],"error")

    def test_high_frequency_is_sustained(self):
        m=fixture()
        x=.05*np.sin(2*np.pi*12000*np.arange(44100)/44100)
        m["audio"]=sm.pcm_stats(np.stack([x,-x],axis=1),44100)
        self.assertEqual(results(m),dict(hiss="review"))
        self.assertFalse(results(m,end=24))

    def test_exposure_and_look(self):
        rows=[]
        for kind,value in [("pov",32),("identity",132)]:
            m=fixture()
            m["video"]["luma"][:]=value
            rows.extend([qc.evaluate(m,0,240,kind)]*2)
        self.assertEqual(rows[0]["status"],"review")
        self.assertIn("亮度",qc.compare_look(rows)["review"])

    def test_history_is_separate_and_files_deduplicated(self):
        calls=[]
        def scan(media,p):
            calls.append(p.name)
            m=fixture()
            if p.name=="old":
                m["video"]["panel"][:]=True
            else:
                m["video"]["panel"][:40]=True
            return m
        c=dict(first=50,count=80,path="active",shot="S01",kind="finish",source="<name>",fps=240)
        with patch("source_qc.alternatives",return_value=[(Path("old"),"finish","archive")]),redirect_stdout(StringIO()):
            r=qc.run(None,None,dict(round=1,sha256="ref"),dict(clips=[c,dict(c,first=150)]),True,scan)
        self.assertEqual(calls,["active","old"])
        self.assertEqual(r["status"],"pass")
        self.assertEqual([s["full"]["status"] for s in r["sources"]],["error","error"])
        self.assertIn("&lt;name&gt;",view.page(r))
        self.assertNotIn("<name>",view.page(r))
        with tempfile.TemporaryDirectory() as td,redirect_stdout(StringIO()):
            view.write(Path(td),r)
            self.assertTrue((Path(td)/"source-qc.json").is_file())

    def test_corrupt_source_cannot_pass(self):
        c=dict(first=0,count=10,path="x",shot="S01",kind="finish",source="x",fps=240)
        def broken(*args):
            raise ValueError("missing")
        with redirect_stdout(StringIO()):
            r=qc.run(None,None,dict(round=1,sha256="ref"),dict(clips=[c]),scan=broken)
        self.assertEqual(r["status"],"error")
        self.assertIn("missing",view.page(r))

    def test_cli_exclusion(self):
        with redirect_stderr(StringIO()):
            for args in (["--include-history"],["--check-sources","--render"],
                         ["--check-sources","--legacy-timing"],["--check-sources","--proof"]):
                with self.assertRaises(SystemExit):
                    edit.parse_args(["plan",*args])

    def test_serious_problem_prevents_render(self):
        with tempfile.TemporaryDirectory() as td,redirect_stdout(StringIO()):
            root=Path(td)
            (root/"takes").mkdir()
            (root/"exports").mkdir()
            plan=root/"plan.json"
            plan.write_text('{"round": 1, "sha256": "x"}',encoding="utf8")
            args=edit.parse_args([str(plan),"--legacy-timing","--base","--render"])
            clip=dict(first=0,count=240,n=120,shot="S01",kind="finish",source="a",fps=240,
                      path="x",moments={})
            timeline=dict(clips=[clip],frames=120,kills={},overlays=[])
            m=fixture()
            m["video"]["panel"][:]=True
            with patch("edit.setup.owned",return_value=root),patch("edit.setup.settings",return_value={}), \
                    patch("edit.probes.media",return_value=(root,None,None)),patch("edit.collect",return_value={}), \
                    patch("edit.assemble",return_value=timeline),patch("source_metrics.scan",return_value=m), \
                    patch("render_edit.render") as render:
                self.assertEqual(edit.run(args),2)
                render.assert_not_called()
                f,=(root/"exports").glob("*/source-qc.json")
                self.assertEqual(edit.read(f)["status"],"error")
