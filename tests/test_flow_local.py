"""C1-C3 spatial controls, generated entirely in memory."""
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
try:
    import cv2 as cv
except ModuleNotFoundError:
    cv=None
else:
    import numpy as np
    from flow_scan import Motion
    import flow_local as lc
    import local_view


@unittest.skipUnless(cv is not None,"tracking-v1 only")
class LocalTests(unittest.TestCase):
    def setUp(self):
        cv.setNumThreads(2)
        cv.setRNGSeed(0)
        rng=np.random.default_rng(42)
        self.a,self.b=[cv.GaussianBlur(rng.integers(0,255,(270,480,3),np.uint8),(3,3),.55) for _ in range(2)]

    def scan(self,seq,fps=480):
        m=Motion(dict(first=21,count=len(seq),fps=fps,kind="pov"))
        for j,img in enumerate(seq):
            m.add(j+21,img)
            self.assertLessEqual(len(m.local.images),fps//120)
        r=m.finish()["local"]
        self.assertEqual(sum(e['gap'] for e in r['rows']),len(seq)-1)
        json.dumps(r,allow_nan=False)
        return r

    def test_translation_and_margin(self):
        mat=np.array([[1.,0.,40],[0.,1.,-10],[0.,0.,1.]])
        pred,valid=lc.compensated(self.a,mat)
        self.assertFalse(valid[:,:43].any())
        self.assertFalse(valid[-13:].any())
        self.assertTrue(valid[100,150])
        np.testing.assert_array_equal(pred[100,150],self.a[110,110])
        cur=pred.copy()
        cur[:,:40]=255
        self.assertFalse(lc.differences(pred,cur,valid)[0].any())

    def test_no_support(self):
        for mat in (np.eye(2),None,np.eye(3)*np.nan,np.array([[1.,0.,440],[0.,1.,0],[0.,0.,1.]])):
            self.assertEqual(lc.compensated(self.a,mat),(None,None))
        r=self.scan([self.a*0]*5)
        self.assertEqual(r['counts'],{'unknown':4})

    def test_exposure(self):
        a=np.full_like(self.a,110)
        for d in (25,-25):
            delta,offset=lc.differences(a,cv.add(a,(d,d,d,0)),np.ones((270,480),np.uint8))
            self.assertFalse(delta.any())
            self.assertEqual(offset,d)

    def test_channel_order(self):
        delta=np.zeros((270,480,4),np.uint8)
        delta[:]=[20,17,13,9]
        for w,h in lc.LEVELS:
            values,_,scores=lc.evidence(delta,np.ones((270,480),np.uint8),(w,h))
            self.assertEqual(scores.shape,(h,w))
            self.assertTrue(np.allclose(values[0,0],[20,17,13,9],atol=.01))
            self.assertTrue(scores.min()>1)

    def test_no_cross_cut(self):
        for image in (self.a,self.b):
            self.assertEqual(self.scan([image])["rows"],[])
            self.assertEqual(self.scan([image]*9)["counts"],{"quiet":2})

    def test_local_loss(self):
        p=np.float32([[2,2],[4,4],[110,50]])
        n,l=lc.loss_grid([p,p[1:]],np.eye(3),np.ones((270,480),np.uint8))
        self.assertEqual((n.sum(),l.sum(),l[0,0]),(3,1,1))

    def check_region(self,image,box,fps):
        r=self.scan([self.a]*9+[image]+[self.a]*4,fps)
        row=next(e for e in r["rows"] if e["raw"]==30)
        self.assertEqual((row['gap'],row["state"]),(1,"candidate"))
        self.assertEqual(len(row['heat']),576)
        self.assertIn("<svg",local_view.heat(row,box))
        x,y,u,v=box
        a,b,c,d=row["regions"][0]["box"]
        self.assertLessEqual(max(abs(a-x),abs(b-y),abs(c-u),abs(d-v)),15)
        self.assertFalse(any(e['state']=='candidate' for e in r['rows'] if e['raw']<30))

    def test_previous_miss_patch(self):
        img=self.a.copy()
        img[35:225,120:360]=self.b[35:225,120:360]
        self.check_region(img,[120,35,360,225],240)

    def test_previous_miss_tear(self):
        img=self.a.copy()
        img[100:]=np.roll(img[100:],150,axis=1)
        self.check_region(img,[0,100,480,270],480)

    def test_single_frame_non_anchor(self):
        img=self.a.copy()
        img[75:135,30:105]=0
        self.check_region(img,[30,75,105,135],480)

    def test_separate_regions(self):
        active=np.zeros((18,32),bool)
        active[:3,:4]=True
        active[11:15,20:23]=True
        z=np.zeros_like(active,dtype=np.int32)
        regions=lc.components(active,np.ones((18,32,4)),z,z,z+1,[[0,0,220,148]])
        self.assertEqual(len(regions),2)
        self.assertEqual(sum(r['projected_overlap'] for r in regions),1)
        self.assertEqual(sum(r['border'] for r in regions),1)
        self.assertTrue(all(r['loss'] is None for r in regions))
