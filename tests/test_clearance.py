"""Pure offline clearance tests. No demo, installation, launch or network required."""
import contextlib
import io
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import clearance as cl
import clearance_run as report
import edit
import navmesh
import projection

STATE = ([0,0,0],0,0)


def pose(t,xyz=(0,0,0),**kw):
    return dict(tick=t,xyz=list(xyz),duck=0,alive=True,yaw=0) | kw


def fixture():
    return dict(id="S01",kind="finish",target="p",in_tick=0,out_tick=1,
                tracks=[dict(id="p",points=[pose(0),pose(1)])])


def key(t,xyz,**kw):
    x,y,z = xyz
    return dict(tick=t,xyz=list(xyz),look_at=[x+80,y,z],roll=0,fov=60) | kw


def plane(z=0,x=-300,end=300,slope=0):
    return [(u,v,z+slope*u) for u,v in [(x,-200),(end,-200),(end,200),(x,200)]]


class Body(unittest.TestCase):
    def at(self,point,sign=1,state=STATE):
        x,y,z = point
        camera = projection.Camera(point,(x+sign*100,y,z),60)
        return cl.body_clearance(camera,state,4)

    def test_regions(self):
        for at,name in [((5,0,63),"head"),((0,0,40),"torso"),((2,12,51),"shoulders"),
                        ((3,5,16),"legs")]:
            r = self.at(at)
            self.assertEqual((r["state"],r["part"]),("inside_proxy",name))
            self.assertLess(r["gap"],0)

    def test_aim_matters(self):
        point = (-5,0,63)
        outcome = self.at(point)
        self.assertGreater(outcome["gap"],0)
        self.assertEqual(outcome["state"],"near_clip")
        self.assertEqual(self.at(point,-1)["state"],"margin")
        self.assertEqual(self.at((-35,0,63))["state"],"clear")

    def test_rect_inside_side_and_corner(self):
        half = (3,2,0)
        for a,b,distance in [((-5,0,1),(5,0,1),1), ((0,0,-3),(0,0,4),0),
                             ((4,3,1),(4,3,1),math.sqrt(3)), ((4,0,0),(3,2,0),0)]:
            self.assertAlmostEqual(cl.rectangle_distance(a,b,half),distance)

    def test_crouching_rotation_and_unknown(self):
        r = self.at((0,5,46),state=([0,0,0],90,1))
        self.assertEqual((r["state"],r["part"]),("inside_proxy","head"))
        self.assertNotEqual(self.at((5,0,63),state=([0,0,0],0,1))["state"],"inside_proxy")
        self.assertTrue(self.at((0,0,63),state=([0,0,0],None,0))["approx_yaw"])

    def test_frustum_corners_and_roll(self):
        # The wide plane reaches the head, then the shoulder when rolled.
        pt = (0,0,63)
        state = ([0,16,0],0,0)
        wide = projection.Camera(pt,(100,0,63),130,0)
        narrow = projection.Camera(pt,(100,0,63),50,0)
        roll = projection.Camera(pt,(100,0,63),130,90)
        self.assertEqual(cl.body_clearance(wide,state,4)["clip_part"],"head")
        self.assertEqual(cl.body_clearance(roll,state,4)["clip_part"],"shoulders")
        self.assertEqual(cl.body_clearance(narrow,state,4)["state"],"clear")


class Ground(unittest.TestCase):
    def test_bands_slope_and_duplicates(self):
        floor = cl.Ground(navmesh.Floor([plane(slope=.25)]))
        for gap,expected in [(13,"clear"),(12,"low"),(6,"close"),(2,"grazing"),(0,"grazing"),(-1,"below")]:
            v = floor.probe([8,0,2+gap])
            self.assertEqual((v["state"],v["gap"]),(expected,gap))
        self.assertEqual(floor.probe([0,0,20])["levels"],1)

    def test_layers_and_offmesh(self):
        floor = cl.Ground(navmesh.Floor([plane(),plane(48,0)]))
        self.assertEqual(floor.probe((1,0,72))["state"],"ambiguous")
        self.assertEqual(floor.probe((-1,0,50))["height"],0)
        self.assertEqual(floor.probe((1,0,50))["height"],0)
        self.assertEqual(floor.probe((500,0,50))["state"],"off_mesh")
        self.assertEqual(floor.probe((1,0,50))["state"],"ambiguous")
        self.assertEqual(floor.probe((1,0,20))["height"],0)
        self.assertEqual(cl.Ground(None).probe((1,0,0))["state"],"no_mesh")

    def test_barycentric_axes(self):
        f = navmesh.Floor([[(0,0,4),(100,0,24),(0,100,-6)]])
        self.assertEqual(f.heights(25,10),[8.])
        self.assertEqual(f.heights(0,100),[-6.])

    def test_step_discontinuity(self):
        floor = cl.Ground(navmesh.Floor([plane(end=0),plane(80,x=0)]))
        self.assertEqual(floor.probe((-1,0,30))["state"],"clear")
        self.assertEqual(floor.probe((1,0,30))["state"],"discontinuity")
        self.assertEqual(floor.probe((2,0,30))["state"],"unresolved")


class PathTest(unittest.TestCase):
    def test_crossing_between_clear_endpoints(self):
        keys = [key(0,(-80,0,63)),key(1,(80,0,63))]
        s = cl.check_path(fixture(),{},keys,navmesh.Floor([plane()]))
        hits = [e for e in s["events"] if e["label"]=="target.inside_proxy"]
        self.assertTrue(hits)
        self.assertEqual(hits[0]["base"],0)
        self.assertLess(s["minimum"]["target"]["gap"],0)
        self.assertEqual(s["counts"]["base"],2)
        self.assertTrue(s["complete"])

    def test_moving_secondary(self):
        shot = dict(fixture(),focus="second")
        shot["tracks"].append(dict(id="second",points=[pose(0,(100,-80,0)),pose(1,(100,80,0))]))
        keys = [key(t,(100,0,40)) for t in (0,1)]
        c = cl.check_path(shot,{},keys,None)["counts"]
        self.assertGreater(c["focus.inside_proxy"],0)
        self.assertNotIn("target.inside_proxy",c)

    def test_angle_roll_and_zoom(self):
        k = key(0,(90,0,60))
        for cfg in (dict(fov=130),dict(roll=-130),dict(look_at=[90,50,60])):
            s = cl.check_path(fixture(),{},[k,key(1,(90,0,60),**cfg)],None)
            self.assertGreater(s["extra"],8)

    def test_missing_trajectory_and_held_camera(self):
        shot = fixture()
        shot["tracks"][0]["points"][-1]["alive"]=False
        keys = [key(0,(5,0,63)),key(1,(5,0,63))]
        seg = dict(shot="S01",mode="recorded",origin=0,first=0,count=10,fps=480)
        r = cl.check_path(shot,{},keys,None,seg)
        self.assertEqual(r["counts"]["base"],10)
        self.assertEqual(r["counts"]["path.held"],2)
        self.assertEqual(r["counts"]["target.inside_proxy"],1)
        self.assertEqual(r["counts"]["target.outside_track"],2)
        self.assertGreater(r["counts"]["target.death_transition"],0)
        with self.assertRaises(ValueError):
            cl.check_path(shot,{},keys,None,dict(seg,mode="archive"))

    def test_singular_or_limited_never_complete(self):
        keys = [key(0,(0,0,50)),key(1,(0,0,50),look_at=[-80,0,50])]
        self.assertFalse(cl.check_path(fixture(),{},keys,None)["complete"])
        with patch.object(cl,"MAX_SAMPLES",2):
            s = cl.check_path(fixture(),{},[key(0,(0,0,50)),key(1,(100,0,50))],None)
            self.assertFalse(s["complete"])
            self.assertIn("path.limit",s["counts"])

    def test_report_and_cli(self):
        keys = [key(t,(0,0,40)) for t in (0,1)]
        s = cl.check_path(fixture(),dict(purpose="<script>"),keys,None)
        self.assertNotIn("<script>",report.card(s))
        self.assertIn("进入近似人体",report.card(s))
        args = ["plan.json","--storyboard","b.json","--check-clearance"]
        self.assertTrue(edit.parse_args(args).projection)
        for opts in (args+["--render"],args+["--check-occlusion"],args+["--legacy-timing"],
                     ["plan","--check-clearance"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                edit.parse_args(opts)
