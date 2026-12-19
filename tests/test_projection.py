"""Projection, provenance and retiming checks. All fixtures are offline."""
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from test_camera_motion import fixture
import batch
import edit
import projection as geo
import projection_run as run
import storyboard


def keys():
    return [dict(tick=t,xyz=[0,0,0],look_at=[100,0,0],roll=0,fov=90) for t in (10,20)]


def clip():
    return dict(shot="S01",fps=240,origin=0,lo=4.,hi=6.4,first=15,count=9,n=3,a=5,b=8,
                edges=[0,2.,5.,9.],moments={"5":1})


class Projection(unittest.TestCase):
    def test_coordinates_roll_and_aspect(self):
        cam=geo.at_tick(keys(),15)
        self.assertEqual(cam.pixel([100,0,0]),[960,540])
        self.assertEqual(cam.pixel([100,-100,0]),[1680,540])
        self.assertEqual(cam.pixel([100,0,75]),[960,0])
        self.assertIsNone(cam.pixel([-1,0,0]))
        self.assertIsNone(cam.pixel([0,0,0]))
        c=geo.Camera([0,0,0],[1,0,0],90,90)
        self.assertEqual(c.pixel([100,-50,0]),[960,180])
        with self.assertRaises(ValueError):
            geo.Camera([0,0,0],[0,0,0],90)

    def test_camera_interpolates_eye_and_target(self):
        k=keys()
        k[1].update(xyz=[20,40,10],look_at=[120,80,10],roll=10,fov=80)
        self.assertEqual(geo.at_tick(k,15).pixel([110,40,5]),[960,540])
        self.assertEqual(geo.at_tick(k,25).eye,[20,40,10])

    def test_yaw_wrap_duck_and_death(self):
        rows=[dict(tick=10,xyz=[100,0,0],yaw=179,alive=True),
              dict(tick=20,xyz=[120,0,0],yaw=-179,alive=True,duck=1)]
        self.assertEqual(geo.sample(rows,15)[0],([110,0,0],180,.5))
        self.assertEqual(geo.sample(rows,15,6)[1],"track_gap")
        self.assertEqual(geo.sample(rows,21)[1],"outside_track")
        rows[1]["alive"]=False
        self.assertEqual(geo.sample(rows,15)[1],"death_transition")
        self.assertEqual(geo.sample(rows,20)[1],"not_alive")
        self.assertIsNotNone(geo.sample(rows,10)[0])

    def test_actor_bounds(self):
        cam=geo.at_tick(keys(),10)
        def actor(x,y=0,duck=0):
            return geo.body(cam,[dict(tick=10,xyz=[x,y,0],duck=duck,alive=True,yaw=0)],10)
        self.assertEqual(actor(200)["state"],"inside")
        self.assertGreater(actor(200,duck=1)["marks"]["head"][1],actor(200)["marks"]["head"][1])
        self.assertEqual(actor(50)["state"],"partial")
        self.assertEqual(actor(50)["clipped"][1],0)
        self.assertEqual(actor(-50)["state"],"behind")
        self.assertEqual(actor(5)["state"],"near_plane")
        self.assertEqual(actor(120,700)["state"],"offscreen")

    def test_multiple_subjects_and_fixed_world_point(self):
        shot=dict(target="7",focus="8",point=[200,0,0],tracks=[
            dict(id="7",points=[dict(tick=10,xyz=[100,0,0],alive=True)])],in_tick=10,out_tick=20)
        r=geo.project(shot,geo.tracks(shot),keys(),10)
        self.assertEqual(r["focus"]["state"],"outside_track")
        self.assertEqual(r["event_point"],[960,540])
        # No yaw: conservative extent includes the camera-side corner.
        self.assertEqual(r["target"]["state"],"partial")
        self.assertNotIn("left",r["target"]["marks"])
        shot["tracks"][0]["points"][0]["yaw"]=0
        self.assertEqual(geo.project(shot,geo.tracks(shot),keys(),10)["target"]["state"],"inside")

    def test_half_open_and_replay(self):
        c=clip()
        geo.check_clock(c,5)
        self.assertEqual(geo.frame_for_tick(c,4),5)
        self.assertIsNone(geo.frame_for_tick(c,6.4))
        self.assertEqual(geo.frame_for_source(c,17),6)
        self.assertIsNone(geo.frame_for_source(c,24))
        self.assertEqual(geo.frames_for_tick([c,dict(c,a=9,b=12)],5),[(1,6),(2,10)])
        with self.assertRaises(ValueError):
            geo.check_clock(dict(c,moments={"5":0}),5)

    def test_exposure_quantization(self):
        c=clip()
        self.assertEqual(geo.clock(c,2)["exposure"],[20,23])
        self.assertEqual(geo.clock(dict(c,post=dict(shutter=180)),2)["exposure"],[21,22])
        c.update(edges=[0,2.00001,5.99999,9],post=dict(shutter=360))
        self.assertEqual(geo.clock(c,1)["exposure"],[17,20])
        self.assertEqual(geo.clock(c,2)["exposure"],[21,23])
        with self.assertRaises(ValueError):
            geo.clock(c,3)

    def test_fractional_source_ownership(self):
        c=clip()
        c.update(edges=[0,2.017,3.981,9],fps=480)
        row=geo.clock(c,1)
        self.assertEqual(row["raw"],17)
        self.assertEqual(geo.frame_for_source(c,row["raw"]),6)
        self.assertEqual(row["exposure"],[17,18])

    def test_multiple_or_unused_shutter_contributions(self):
        c=dict(clip(),edges=[0,2.5,5.5,9],post=dict(shutter=360))
        self.assertEqual(geo.exposures_for_source(c,17),[5,6])
        c["post"]["shutter"]=180
        self.assertEqual(geo.exposures_for_source(c,17),[])
        self.assertEqual(geo.exposures_for_source(c,50),[])

    def test_design_does_not_replace_recording(self):
        plan=fixture()
        b=storyboard.build(plan)
        jobs=batch.prepare(plan,None,None,board=b)
        d=run.design(plan,b,jobs)
        self.assertEqual(len(d["shots"]),1)
        self.assertEqual(sum(d["shots"][0]["states"].values()),65)
        c=dict(legacy=True)
        self.assertEqual(run.evidence(None,plan,plan["shots"][0],c),("archive",None))
        with patch("consistency.record_for",return_value=None):
            self.assertEqual(run.evidence(None,plan,plan["shots"][0],dict(legacy=False)),("missing",None))

    def test_bad_origin_rejected(self):
        p=fixture()
        folder="T01-CINE123456abcdef"
        c=dict(legacy=False,source=folder,fps=240,origin=500,path=str(Path("takes")/folder/"raw"/"take0000"))
        q=dict(selection="T01",sha256=p["sha256"],events=["START 499"],
               job=dict(name=p["player"]["name"].lower(),fps=240))
        with patch("consistency.record_for",return_value=q),self.assertRaisesRegex(ValueError,"起点"):
            run.evidence(Path("."),p,p["shots"][0],c)

    def test_cli_offline_scopes(self):
        with redirect_stderr(StringIO()):
            for args in [[],["--storyboard","v","--render"],["--storyboard","v","--check-sources"]]:
                with self.assertRaises(SystemExit):
                    edit.parse_args(["plan","--projection",*args])
