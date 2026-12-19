"""Default timing entry points and local-only Demo discovery."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import demo_source
import demo_index
import edit
import demo


class DefaultEdit(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.local = self.root/".local"
        (self.local/"demos").mkdir(parents=True)
        self.source = self.root/"旧 比赛.dem"
        self.source.write_bytes(b"PBDEMS2\x00raw")
        self.digest = demo_index.fingerprint(self.source)
        self.plan = dict(sha256=self.digest,demo=self.source.name)

    def test_default_cli_drag_and_proof(self):
        for argv in (["plan.json"],["--render","--","plan.json"],["plan.json","--proof"]):
            args=edit.parse_args(argv)
            self.assertTrue(args.finish)
            self.assertTrue(edit.use_rhythm(args,None))
            self.assertIsNone(args.rhythm_demo)

    def test_classic_and_match(self):
        self.assertFalse(edit.use_rhythm(edit.parse_args(["p","--legacy-timing"]),None))
        args=edit.parse_args(["p","--match","old"])
        self.assertFalse(edit.use_rhythm(args,{"schema":"cs2-edit/1"}))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            edit.parse_args(["p","--rhythm-demo","x.dem","--legacy-timing"])

    def test_new_match(self):
        try:
            from rhythm import PROFILE
        except ImportError:
            self.skipTest("needs NumPy")
        args=edit.parse_args(["p","--match","approved"])
        self.assertTrue(edit.use_rhythm(args,{"rhythm":{"profile":PROFILE}}))
        with self.assertRaises(ValueError):
            edit.use_rhythm(args,{"rhythm":{"profile":"unknown"}})

    def test_no_copy_or_path_in_plan(self):
        meta=dict(self.plan,map="de_dust2",rounds=[],roster=[])
        args=demo.arguments([str(self.source)])
        with patch.object(demo,"inspect_demo",return_value=(None,meta)), \
             patch.object(demo,"save",return_value=self.local), contextlib.redirect_stdout(io.StringIO()):
            demo.run_one(self.source,args,self.local)
        self.assertEqual(self.source,demo_source.locate(self.local,self.plan))
        self.assertNotIn(str(self.root),str(meta))
        self.assertEqual([self.source],list(self.root.rglob("*.dem")))

    def test_missing_moved_and_relinked(self):
        demo_source.remember(self.local,self.digest,self.source)
        target=self.source.rename(self.root/"新地址.dem")
        with self.assertRaisesRegex(ValueError,"rhythm-demo"):
            demo_source.locate(self.local,self.plan)
        self.assertEqual(target,demo_source.locate(self.local,self.plan,target))
        demo_source.remember(self.local,self.digest,target)
        self.assertEqual(target,demo_source.locate(self.local,self.plan))

    def test_local_basename_only(self):
        for name in (str(self.source),"../../"+self.source.name,"..\\..\\"+self.source.name):
            with self.assertRaises(ValueError):
                demo_source.locate(self.local,dict(self.plan,demo=name))
        with self.assertRaises(ValueError):
            demo_source.locate(self.local,dict(self.plan,sha256="../other"))
        path=self.source.rename(self.local/"demos"/self.source.name)
        self.assertEqual(path,demo_source.locate(self.local,self.plan))
