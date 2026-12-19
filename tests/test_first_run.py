"""First-use hints must stay private and must not gate offline work."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import batch
import config_guard as guard
import probes
import setup_env as setup


class FirstRun(unittest.TestCase):
    def setUp(self):
        scratch=tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root=Path(scratch.name)
        self.local=self.root/".local"
        self.steam=self.root/"Steam"
        self.user=self.steam/"userdata/12345678"
        self.cfg=self.user/"730/local/cfg"
        self.cfg.mkdir(parents=True)

    def inspect(self):
        loc=dict(steam=self.steam,cs2=self.root,hlae=self.root)
        with (patch.object(probes,"locations",return_value=loc),
              patch.object(probes,"version",return_value="ok"),
              patch.object(probes,"media",return_value=(self.root,[],"OK")),
              patch.object(probes,"parser_info",return_value=dict(numpy="ok",demoparser2="ok")),
              patch.object(probes,"gpu",return_value=[]),patch.object(probes,"compiler",return_value=False),
              patch.object(guard,"active_user",return_value=12345678)):
            return setup.inspect(self.root,self.local,{},30,480)

    def test_missing_is_advisory(self):
        result=self.inspect()
        self.assertTrue(result["ready"])
        warnings={r["id"] for r in result["checks"] if r["state"]=="warn"}
        self.assertTrue({"profile","gpu","compiler"}<=warnings)
        text=setup.describe(result)
        for phrase in ("退出一次","--base","csc.exe","离线预演"):
            self.assertIn(phrase,text)
        self.assertNotIn("12345678",json.dumps(result["checks"]))
        self.assertFalse(self.local.exists())

    def test_only_presence_for_the_active_user(self):
        for name in guard.FILES:
            (self.cfg/name).touch()
        (self.user/"config").mkdir()
        (self.user/"config/localconfig.vdf").touch()
        with (patch.object(Path,"read_bytes",side_effect=AssertionError("private file")),
              patch.object(Path,"read_text",side_effect=AssertionError("private file"))):
            for account,expected in ((0,True),(12345678,True),(23456789,False)):
                with patch.object(guard,"active_user",return_value=account):
                    self.assertEqual(probes.cs2_profile(self.steam)[0],expected)

    def test_pending_takes_priority(self):
        (self.local/"guard").mkdir(parents=True)
        (self.local/"guard/pending.json").touch()
        with patch.object(probes,"cs2_profile",side_effect=AssertionError("resolve pending first")):
            report=self.inspect()
        self.assertFalse(report["ready"])
        self.assertNotIn("退出一次",setup.describe(report))

    def test_live_finish_probe(self):
        with (patch.object(probes,"compiler",return_value=True),patch.object(probes,"run") as run):
            self.assertEqual(batch.finish_warnings(self.local,{}),[])
            self.assertEqual(run.call_args.args[0][-2:],[batch.HERE/"finish.py","--check"])
        with (patch.object(probes,"compiler",return_value=False),
              patch.object(probes,"run",side_effect=subprocess.TimeoutExpired("finish",60))):
            self.assertEqual(len(batch.finish_warnings(self.local,{})),2)
