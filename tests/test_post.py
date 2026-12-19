"""01-C. Pure offline checks with an in-memory plan, motion and PCM."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
from test_storyboard import fixture
import cutlist
import edit
import post
import storyboard as sb

try:
    import numpy as np
except ImportError:
    np = None


class Post(TestCase):
    def setUp(self):
        self.plan = fixture()
        self.plan["shots"][0]["before_hit"] = 90
        self.cue = dict(shot="S03",tick=90,frames=12)
        self.g = dict(title="1v2",card=None,design=dict(title=self.cue))

    def build(self, data, sid="S03", prev=None):
        return sb.build(self.plan,dict(shots={sid:dict(post=data)}),prev)

    def test_revision_retains_other_decisions_and_digest(self):
        a = sb.build(self.plan,dict(graphics=self.g,shots=dict(S01=dict(
            post=dict(shutter=210,focus=dict(push=.04,blur=2))))))
        original = deepcopy(a)
        b = self.build(dict(focus=dict(blur=3)),"S01",a)
        self.assertEqual(b["shots"][0]["post"],dict(shutter=210,focus=dict(push=.04,blur=3)))
        c = sb.build(self.plan,dict(graphics=dict(title=None,design=dict(color="#aabbcc"))),b)
        self.assertEqual(c["graphics"]["design"],dict(color="#aabbcc"))
        self.assertEqual(self.build({},"S01",b)["shots"][0]["post"],{})
        self.assertEqual(a,original)
        sb.check(self.plan,c)
        c["shots"][0]["post"]["shutter"] = 360
        with self.assertRaises(ValueError):
            post.decisions(self.plan,c)

    def test_bounds_and_protection(self):
        for bad in [dict(trim=[59,111]),dict(trim=[70,110]),dict(trim=[82,120]),
                    dict(pace=[[0,1],[.9,1]]),dict(pace=[[0,1],[0,2],[1,1]]),
                    dict(pace=[[0,1],[1,2.21]]),dict(shutter=179),dict(shutter=True),
                    dict(motion=float("nan")),dict(gain_db=1),dict(fade_ms=2.5),
                    dict(focus=dict(blur=1)),dict(focus=dict(push=.3)),dict(mute=True)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.build(bad)
        shots = post.decisions(self.plan,self.build(dict(trim=[81,111])))
        self.assertEqual(shots[2]["edit_out"],111)

    def test_invalid_design(self):
        for spec in [dict(title=dict(self.cue,anchor="end")),dict(title=dict(self.cue,shot="S01")),
                     dict(asset="bad"),dict(color="blue"),dict(card_style="unknown")]:
            with self.subTest(spec=spec),self.assertRaises(ValueError):
                sb.build(self.plan,dict(graphics=dict(design=spec)))

    def test_tick_anchor_retimed_and_missing_or_duplicate_event(self):
        b = sb.build(self.plan,dict(graphics=self.g))
        c = dict(shot="S03",lo=88,hi=92,a=100,b=105,n=5,fps=240,edges=[0,1,3,5,9,15])
        self.assertEqual(post.overlays(b,[c],[],140)[0]["start"],103)
        for parts,total in [([c,c],140),([dict(c,lo=91)],140),([c],110)]:
            with self.assertRaises(ValueError):
                post.overlays(b,parts,[],total)

    def test_multisegment_clock_and_ownership(self):
        b = sb.build(self.plan,dict(shots=dict(S01=dict(level="required",post=dict(shutter=195)))))
        shots = post.decisions(self.plan,b)
        c = dict(shot="S01",count=60,fps=240,lo=31,hi=47,hits=[])
        clips = [c,dict(c,lo=52,hi=68),dict(c,shot="S03",hits=[90,95])]
        post.bind(clips,shots)
        self.assertEqual(clips[1]["shot_clock"],[.25,.5])
        self.assertEqual(clips[1]["post"]["shutter"],195)
        clips[-1]["hits"].pop()
        with self.assertRaises(ValueError):
            post.bind(clips,shots)
        with self.assertRaises(ValueError):
            post.bind(clips[2:],shots)

    def test_match_checks_each_shutter(self):
        import continuity
        old = dict(schema="cs2-edit/1",sha256=self.plan["sha256"],round=2,fps=120,
                   shutter="per-shot",clips=[dict(shot="S01",legacy=False,n=80,source="a",post=dict(shutter=210)),
                                            dict(shot="S02",legacy=False,n=40,source="b")])
        self.assertEqual(continuity.pin(self.plan,old,[]),dict(S01="a",S02="b"))
        changed = deepcopy(old)
        changed["clips"][0]["post"]["shutter"]=180
        with self.assertRaisesRegex(ValueError,"快门角"):
            continuity.conform(changed,old,[])
        with self.assertRaisesRegex(ValueError,"快门角"):
            continuity.pin(self.plan,dict(old,shutter=270),[])

    def test_conflicting_options_and_assets(self):
        b = sb.build(self.plan,dict(graphics=dict(design=dict(card_style="silver",asset="f"*64))))
        res = dict(rhythm=dict(audio="native-pcm"),clips=[dict(shot="S03",post=dict(focus=dict(push=.02)))])
        for flags in [[],["--no-title"],["--legacy-timing"],["--base"],["--card-layer","bar.mov"]]:
            with self.subTest(flags=flags),self.assertRaises(ValueError):
                post.configure(b,edit.parse_args(["plan.json",*flags]),res,{})
        args = edit.parse_args(["plan.json","--logo","team.png"])
        self.assertEqual(post.configure(b,args,res,{}),dict(S03=dict(push=.02)))
        self.assertEqual(args.card_color,"#CAD1DC")
        with self.assertRaises(ValueError):
            post.configure(b,args,res,dict(S03=dict(push=.03)))

    def test_assemble_and_fire_lock(self):
        if np is None:
            self.skipTest("NumPy")
        import rhythm
        r = object.__new__(rhythm.Rhythm)
        r.actions = {i:("run",10,200) for i in range(200)}
        r.locks = [(t,"fire",7,13) for t in (90,95)]
        r.media,r.last = None,200
        sources = {k:[dict(origin=60,fps=240,usable=240,path="fixture",label=k)] for k in ("S03","S04")}
        def run(g):
            b = sb.build(self.plan,dict(graphics=g,shots=dict(S03=dict(
                post=dict(trim=[64,120],pace=[[0,2],[1,2]],shutter=200)))))
            with patch("rhythm.motion",side_effect=lambda *a:np.zeros(210)):
                return cutlist.assemble(self.plan,sources,r,b)
        v = run(self.g)
        c, = v["clips"]
        self.assertEqual((c["lo"],c["hi"],v["shutter"]),(64,120,200))
        self.assertEqual(v["overlays"][0]["start"],v["kills"][90])
        self.assertAlmostEqual(np.diff(c["edges"])[v["kills"][90]],2.,places=4)
        with self.assertRaisesRegex(ValueError,"冲突"):
            run(dict(card="A",design=dict(title=self.cue,card=self.cue)))

    def test_gain_fades_only_once_and_protects_tail(self):
        if np is None:
            self.skipTest("NumPy")
        import native_audio
        clips = [dict(shot="S01",a=i,b=i+40,post=dict(gain_db=-6,fade_ms=250)) for i in (0,40)]
        for events in ([],[dict(sound_sample=29500)]):
            track = np.ones((32000,2),dtype=np.float32)
            logs = [dict(start_frame=0,events=events,shots=["S01"])]
            native_audio.apply_levels(track,clips,logs)
            self.assertAlmostEqual(track[15999,0],10**(-6/20),places=6)
            self.assertAlmostEqual(track[-1,0],10**(-6/20) if events else 0.,places=6)
            self.assertEqual(logs[0]["levels"]["S01"]["fade_samples"],0 if events else 12000)
