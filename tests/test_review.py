"""Synthetic event, matching and reporting tests. No external footage."""
import contextlib
import io
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import edit
import review_run as rr
import review_events as ev
import review_view
try:
    import numpy as np
    import flow_local
except ModuleNotFoundError:
    np=None


def region(x=30):
    return dict(box=[x,30,x+90,120],cells=list(range(36)),area=.0625,points=60,
                loss=1.,residual=[50,17,16,6],border=False,actor=None)


def clip():
    return dict(index=1,source="<test>",shot="S01",kind="runner",origin=12,count=64,
                mask_mode="recorded",keys_digest="k",first=10,fps=240,
                local=dict(rows=[],counts={}),motion=dict(rows=[]),d1=dict(flags=[]),d2=dict(samples=[]))


class Events(unittest.TestCase):
    def setUp(self):
        self.c=c=clip()
        self.r=dict(round=4,sha256="demo",storyboard="story",clips=[c])
        self.g=dict(schema="cs2-clearance/1",mode="recorded",round=4,storyboard="story",
                    shots=[dict(c,expected=64,complete=True,events=[])])
        self.o=dict(schema="cs2-occlusion-evidence/1",round=4,storyboard="story",resolution=[1920,1080],
                    segments=[dict(c,mode="recorded",events=[])])

    def test_routing(self):
        args=["plan","--clearance-evidence","a","--occlusion-evidence","b"]
        self.assertTrue(edit.parse_args(args+["--check-motion","--storyboard","board"]).check_motion)
        for extra in ([],["--check-motion"],["--render","--storyboard","board"]):
            with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                edit.parse_args(args+extra)

    def test_time_and_space(self):
        rows=[dict(raw=n,regions=[region(),region(300)]) for n in [13,15,17,40]]
        tracks=list(ev.tracks(rows,240))
        self.assertEqual(sorted(map(len,tracks)),[1,1,3,3])
        self.assertTrue(all(len(set(z["box"][0] for n,z in t))==1 for t in tracks))

    def test_no_suppression_of_large_actor_change(self):
        z=dict(region(),actor=1.,area=.34)
        r=ev.local_event(self.c,[(12,z)],{})
        self.assertEqual(r["level"],"priority")
        self.assertIn("actor",r["reasons"])

    def test_sweep_and_single_black(self):
        track=[(i,region(15*i)) for i in range(1,9)]
        self.assertEqual(ev.local_event(self.c,track,{})["level"],"context")
        track[4][1]["dark"]=1.
        self.assertEqual(ev.local_event(self.c,track,{})["level"],"priority")

    def test_turn_requires_displacement(self):
        c=self.c
        c["d1"]["flags"]=[dict(raw=12,codes=["jump"])]
        p=dict(model="translation",gap=1,dx=0,dy=0)
        c["motion"]["rows"]=[dict(raw=12,state="complex",pairs=[p,dict(gap=2,drift_px=.3)])]
        self.assertEqual(ev.analyze(c)[0]["level"],"review")
        p["dx"]=7
        self.assertEqual(ev.analyze(c)[0]["level"],"context")

    def test_no_evidence_is_not_clear(self):
        self.c["local"]["rows"]=[dict(raw=12,state="unknown")]
        self.assertEqual(ev.analyze(self.c)[0]["level"],"uncertain")

    def test_static_edge_is_review_only_without_flow_at_peak(self):
        import shot_sanity
        self.c["d1"]["edge_black"]=[dict(start=10,last=52,peak=10,samples=43,area=.065,
                                       box=[203,145,480,270])]
        summary=rr.build(self.r)
        self.assertEqual(summary["windows"],{"review":1})
        c=summary["clips"][0]
        self.assertEqual(c["queue"][0]["reasons"],["edge_black"])
        self.assertIn("最大覆盖 6.5%",review_view.page(self.r,summary))
        flags=[]
        shot_sanity.visual(None,c,self.c,lambda *args: flags.append(args))
        self.assertEqual([(s,k,n) for s,k,_,n in flags],[("review","visual",10)])

    def test_global_exposure_preserves_blank(self):
        self.c["local"]["rows"]=[dict(raw=12,state="unknown",exposure=True)]
        self.c["motion"]["rows"]=[dict(raw=12,state="break")]
        self.c["d1"]["flags"]=[dict(raw=12,codes=["black"])]
        self.assertEqual({e["level"] for e in ev.analyze(self.c)},{"priority","context"})

    @unittest.skipUnless(np is not None,"tracking-v1")
    def test_exposure_needs_structure(self):
        a=np.random.default_rng(14).integers(10,200,(270,480,3),np.uint8)
        self.assertTrue(flow_local.exposure(a,a+28))
        self.assertFalse(flow_local.exposure(a,np.zeros_like(a)))
        b=a+28
        b[100:130,150:180]=0
        self.assertFalse(flow_local.exposure(a,b))

    def test_mismatch(self):
        for item,k,value in [(self.g,"mode","design"),(self.g,"round",5),(self.o,"storyboard","s"),
                             (self.o["segments"][0],"source","other"),(self.g["shots"][0],"keys_digest","x"),
                             (self.o["segments"][0],"fps",480),(self.g["shots"][0],"expected",65)]:
            old=item[k]
            item[k]=value
            with self.assertRaises(ValueError):
                rr.build(self.r,self.g,self.o)
            item[k]=old
        self.g["shots"].clear()
        with self.assertRaises(ValueError):
            rr.build(self.r,self.g,self.o)

    def test_matching_and_fusion(self):
        self.c["local"]["rows"]=[dict(raw=20,state="candidate",regions=[dict(region(),area=.03)])]
        self.o["segments"][0]["events"]=[dict(start=20,last=23,hint="environment_candidate")]
        r=rr.build(self.r,self.g,self.o)
        self.assertEqual(r["windows"],{"priority":1})
        self.o["segments"][0]["events"][0]["start"]=21
        self.assertEqual(rr.build(self.r,self.g,self.o)["windows"],{"review":1})
        self.o["segments"][0]["events"][0]["last"]=99
        with self.assertRaises(ValueError):
            rr.build(self.r,self.g,self.o)

    def test_geometry_and_escape(self):
        self.g["shots"][0]["events"]=[dict(label="target.near_clip",first=dict(raw=15),last=dict(raw=18))]
        summary=rr.build(self.r,self.g,self.o)
        self.assertEqual(summary["windows"],{"priority":1})
        page=review_view.page(self.r,summary)
        self.assertIn("&lt;test&gt;",page)
        self.assertNotIn("<test>",page)

    def test_queue(self):
        es=[ev.event("motion",k,k,level,"jump") for k,level in
            [(20,"priority"),(10,"review"),(60,"review"),(65,"context"),(70,"uncertain")]]
        q=rr.queue(es,240)
        self.assertEqual([(a["level"],a["start"],a["last"]) for a in q],
                         [("priority",10,20),("review",60,60)])
