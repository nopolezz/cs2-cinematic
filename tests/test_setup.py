"""Run on Windows with python -B -X utf8 -m unittest discover -s tests -v."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
PKG=Path(".agents/skills/cs2-cinematic")
sys.path.insert(0,str(ROOT/PKG/"scripts"))
import setup_env as setup
import probes
import portable

class Setup(unittest.TestCase):
    def setUp(self):
        self.scratch=tempfile.TemporaryDirectory(prefix="cs2 测试 ")
        self.addCleanup(self.scratch.cleanup)
        self.root=Path(self.scratch.name)
        (self.root/"Start.cmd").touch()
        self.local=self.root/".local"
        redirect=patch.object(setup,"ROOT",self.root)
        redirect.start()
        self.addCleanup(redirect.stop)

    def test_ownership(self):
        self.local.mkdir()
        f=self.local/"runtime.json"
        f.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            setup.owned(self.root,True)
        self.assertEqual(f.read_bytes(),b"keep")
        self.assertEqual(list(self.local.iterdir()),[f])

    def test_repeat_preserves_user_files(self):
        area=setup.owned(self.root,True)
        for sub in setup.FOLDERS:
            (area/sub/"keep").write_bytes(b"keep")
        setup.owned(self.root,True)
        for sub in setup.FOLDERS:
            self.assertEqual((area/sub/"keep").read_bytes(),b"keep")

    def test_damaged_pointer(self):
        setup.owned(self.root,True)
        (self.local/"active.txt").write_text("../../outside")
        with self.assertRaises(ValueError):
            setup.python_for(self.local,{})

    def test_reject_relative_or_unknown_paths(self):
        setup.owned(self.root,True)
        for cfg in ({"parser_python":"relative.exe"},{"launch":"bad"}):
            (self.local/"paths.json").write_text(json.dumps(cfg))
            with self.assertRaises(ValueError):
                setup.settings(self.local)

    def test_external_steam_library(self):
        steam=self.root/"steam"
        lib=self.root/"另一块盘"
        (steam/"steamapps").mkdir(parents=True)
        (steam/"Steam.exe").touch()
        game=lib/"steamapps/common/Counter-Strike Global Offensive"
        for name in ("game/bin/win64/cs2.exe","game/csgo/gameinfo.gi"):
            f=game/name
            f.parent.mkdir(parents=True,exist_ok=True)
            f.touch()
        (steam/"steamapps/libraryfolders.vdf").write_text('"path"   '+json.dumps(str(lib),ensure_ascii=False),encoding="utf8")
        with patch.object(probes,"run",side_effect=AssertionError("must not launch")):
            result=probes.locations(self.root,{"steam":str(steam),"hlae":str(self.root/"missing")},[])
        self.assertEqual(result["cs2"],game)
        self.assertIsNone(result["hlae"])

    def test_missing_components(self):
        cfg={k:str(self.root/"missing") for k in setup.PATHS}
        with patch.object(probes,"gpu",return_value=[]):
            out=setup.inspect(self.root,self.local,cfg,30,480)
        self.assertFalse(out["ready"])
        self.assertEqual({c["id"] for c in out["checks"] if c["state"]=="missing"},
                         {"parser","steam","cs2","hlae","media"})
        self.assertFalse(self.local.exists())
        self.assertNotIn(str(self.root),setup.describe(out))

    def test_read_only_and_portable(self):
        shutil.copy2(ROOT/"Start.cmd",self.root/"Start.cmd")
        shutil.copytree(ROOT/PKG,self.root/PKG)
        helper=self.root/PKG/"scripts/setup_env.py"
        cmd=[sys.executable,"-I","-B","-X","utf8",helper]
        def check(mode):
            r=subprocess.run([*cmd,mode,"--json"],capture_output=True,cwd=self.root,timeout=90)
            self.assertIn(r.returncode,[0,2],r.stderr)
            public=json.loads(r.stdout)
            self.assertNotIn("paths",public)
            self.assertEqual(public["ready"],r.returncode==0)
        check("doctor")
        self.assertFalse(self.local.exists())
        check("init")
        self.assertTrue((self.local/"report.md").is_file())
        self.assertFalse((self.local/"active.txt").exists())
        self.assertEqual(list((self.local/"envs").iterdir()),[])

    def test_install_noop_for_existing_parser(self):
        with patch.object(probes,"parser_info",return_value={"demoparser2":"tested"}), \
             patch.object(setup,"install_parser",side_effect=AssertionError("must not reinstall")), \
             patch.object(setup,"inspect",return_value={"checks":[],"ready":True,"encoder_list":[]}), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(setup.main(["install-parser"]),0)
        self.assertFalse((self.local/"active.txt").exists())

    @unittest.skipUnless(sys.version_info[:2]==(3,12),"Windows CPython 3.12 wheels")
    def test_venv_failure_never_switches(self):
        # Real isolated venv creation, then pip against an empty offline wheel directory.
        setup.owned(self.root,True)
        pointer=self.local/"active.txt"
        previous="parser-"+"a"*32
        pointer.write_text(previous)
        wheels=self.root/"empty wheels"
        wheels.mkdir()
        with self.assertRaises(subprocess.CalledProcessError):
            setup.install_parser(self.local,wheels)
        self.assertEqual(pointer.read_text(),previous)
        self.assertEqual(len(list((self.local/"envs").glob("*/Scripts/python.exe"))),1)
        self.assertFalse(list((self.local/"envs").glob("*/Lib/site-packages/demoparser2")))

    def test_storage(self):
        self.assertAlmostEqual(setup.estimate(30,480),41.714,places=2)

    def test_damaged_archive(self):
        setup.owned(self.root,True)
        name=portable.TOOLS["hlae"][1]
        (self.root/name).write_bytes(b"not a release")
        with patch.object(portable,"unpack",side_effect=AssertionError("must verify first")), \
             self.assertRaisesRegex(ValueError,"校验"):
            portable.install("hlae",self.local,self.root,True)
        self.assertFalse((self.local/"tools/HLAE").exists())

    def test_no_network_when_offline(self):
        with patch("urllib.request.urlopen",side_effect=AssertionError("offline")), \
             self.assertRaisesRegex(ValueError,"离线"):
            portable.fetch("media",self.root/"out.zip",self.root,True)

    def test_network_retry_limit(self):
        with patch.object(portable,"_once",side_effect=TimeoutError()) as transfer, \
             patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(TimeoutError):
                portable.fetch("hlae",self.root/"out.zip",self.root,False)
            self.assertEqual(transfer.call_count,3)

    def test_no_retry_on_hash_error(self):
        with patch.object(portable,"_once",side_effect=ValueError("hash")) as transfer:
            with self.assertRaises(ValueError):
                portable.fetch("hlae",self.root/"out.zip",self.root,False)
            self.assertEqual(transfer.call_count,1)

    def test_transient_network_fallback_checks_hash(self):
        import hashlib
        key="hlae"
        item=("HLAE","test.zip","https://example.invalid/",3,hashlib.sha256(b"zip").hexdigest())
        target=self.root/"verified.zip"
        with patch.dict(portable.TOOLS,{key:item}), \
             patch("subprocess.run",return_value=subprocess.CompletedProcess([],28,stderr=b"timeout")), \
             patch("urllib.request.urlopen",return_value=io.BytesIO(b"zip")), \
             patch("time.sleep"),contextlib.redirect_stdout(io.StringIO()):
            portable.fetch(key,target,self.root,False)
        self.assertEqual(target.read_bytes(),b"zip")

    def test_zip_cannot_escape(self):
        for member in ("../keep","a/../keep","C:/keep","/keep","keep:ads"):
            file=self.root/"bad.zip"
            with zipfile.ZipFile(file,"w") as z:
                z.writestr(member,b"forbidden")
            with self.assertRaises(ValueError):
                portable.unpack(file,self.root/"unpack")
        self.assertFalse((self.root/"keep").exists())

    def test_never_overwrite(self):
        setup.owned(self.root,True)
        path=self.local/"tools/ffmpeg"
        path.mkdir()
        (path/"file").write_bytes(b"original")
        with patch.object(portable,"fetch",side_effect=AssertionError("must not fetch")), \
             self.assertRaisesRegex(ValueError,"已存在"):
            portable.install("media",self.local,self.root,False)
        self.assertEqual((path/"file").read_bytes(),b"original")

    def test_cancel_install(self):
        shutil.copy2(ROOT/"Install.cmd",self.root/"Install.cmd")
        shutil.copytree(ROOT/PKG,self.root/PKG)
        p=subprocess.run([str(self.root/"Install.cmd")],cwd=self.root,input=b"N\r\n",
                         capture_output=True,timeout=15)
        self.assertEqual(p.returncode,5)
        self.assertFalse(self.local.exists())

    def test_clean_install_no_changes_when_ready(self):
        with patch.object(probes,"parser_info",return_value={"demoparser2":"tested"}), \
             patch.object(probes,"locations",return_value={"hlae":self.root}), \
             patch.object(probes,"media",return_value=(self.root,[],"ok")), \
             patch.object(portable,"install",side_effect=AssertionError("do not reinstall")), \
             patch.object(setup,"install_parser",side_effect=AssertionError("do not reinstall")), \
             patch.object(setup,"inspect",return_value={"checks":[],"ready":True,"encoder_list":[]}), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(setup.main(["install"]),0)
        self.assertFalse((self.local/"active.txt").exists())

if __name__=="__main__":
    unittest.main()
