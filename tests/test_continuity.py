import json
import unittest

import test_edit
import test_batch
import continuity
import batch
import cutlist
import director


class Continuity(unittest.TestCase):
    def setUp(self):
        self.plan,self.sources=test_edit.fixture()
        self.ref=json.loads(json.dumps(cutlist.assemble(self.plan,self.sources)))

    def test_trim_one_frame(self):
        source=self.sources["S02"][0]
        source.update(label="new",usable=source["usable"]-1)
        edit=cutlist.assemble(self.plan,self.sources)
        continuity.conform(edit,self.ref,["S02"])
        self.assertEqual(edit["kills"],self.ref["kills"])
        self.assertEqual(edit["frames"],self.ref["frames"])
        self.assertEqual(edit["overlays"],self.ref["overlays"])
        clip=edit["clips"][1]
        self.assertEqual(clip["edges"][-1],clip["count"])
        self.assertTrue(all(y-x>=.999999 for x,y in zip(clip["edges"],clip["edges"][1:])))

    def test_regenerate_if_action_or_source_changed(self):
        for sid in ["S04","S06"]:
            self.sources[sid][0]["label"]="different"
            with self.assertRaises(ValueError):
                continuity.conform(cutlist.assemble(self.plan,self.sources),self.ref,[sid])
            self.sources[sid][0]["label"]=sid
        with self.assertRaises(ValueError):
            continuity.conform(cutlist.assemble(self.plan,self.sources),self.ref,["S02"])

    def test_pin_uses_names_only(self):
        self.ref["clips"][0]["path"]="not-used"
        names=continuity.pin(self.plan,self.ref,["S02"])
        self.assertNotIn("S02",names)
        self.assertEqual(names["S01"],"S01")
        for change in [dict(round=9),dict(sha256="f"*64),dict(fps=60)]:
            with self.assertRaises(ValueError):
                continuity.pin(self.plan,dict(self.ref,**change),[])
        for shots in [["S02","S02"],["S80"]]:
            with self.assertRaises(ValueError):
                continuity.pin(self.plan,self.ref,shots)

    def test_clock_and_cut_damage(self):
        for field,value in [("a",1),("count",0),("n",-3)]:
            ref=json.loads(json.dumps(self.ref))
            ref["clips"][0][field]=value
            with self.assertRaises(ValueError):
                continuity.conform(cutlist.assemble(self.plan,self.sources),ref,[])


class CameraControl(unittest.TestCase):
    def test_custom_is_previewed_and_hashed(self):
        p=test_batch.plan()
        jobs=batch.prepare(p,["T02"],None)
        cam=dict(jobs[0]["override"],keys=jobs[0]["camera"]["backups"][0]["keys"])
        alternate=batch.prepare(p,["T02"],None,[cam])
        self.assertEqual(alternate[0]["job"]["keys"],cam["keys"])
        self.assertEqual(alternate[0]["camera"]["selected"]["keys"],cam["keys"])
        self.assertNotEqual(batch.signature(p,jobs),batch.signature(p,alternate))
        for ids,cams in [(["T01"],[cam]),(["T02"],[cam,cam]),(["T02"],[dict(cam,sha256="x")])]:
            with self.assertRaises(ValueError):
                batch.prepare(p,ids,None,cams)

    def test_front_entrance_and_weapon_side(self):
        for kind in ["identity","switch"]:
            s=test_batch.plan()["shots"][0]
            s["kind"]=kind
            s["camera"]["height_hint"]=54
            best=director.rank(s,None)["selected"]
            self.assertTrue(all(k["xyz"][0]>k["look_at"][0] for k in best["keys"]))
            if kind=="switch":
                self.assertLess(best["keys"][0]["xyz"][1],0)
