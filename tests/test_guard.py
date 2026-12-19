import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS=Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"
sys.path.insert(0,str(SCRIPTS))
import config_guard as g
import setup_env as setup

class ConfigProtection(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory(prefix="临时 测试 ")
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.work=setup.owned(self.root,True)
        self.base=self.root/"steam"
        self.guard=g.Guard(self.base,self.work)
        users=patch.object(g,"active_user",return_value=0)
        self.active=users.start()
        self.addCleanup(users.stop)
        self.cfg=self.guard.config("42")
        self.cfg.mkdir(parents=True)
        self.launch=self.base/"userdata/42/config/localconfig.vdf"
        self.launch.parent.mkdir()
        self.launch.write_bytes(b'"apps"\n{\n\t"730"\n\t{\n\t\t"LaunchOptions" "-test"\n\t}\n}\n"730"\n{\n"token" "private"\n}')
        self.before={}
        for name,options in g.PROFILE.items():
            values={k:"1" for k in options}
            if name==g.VIDEO:
                values.update({"setting.defaultres":"1440","setting.defaultresheight":"1080",
                               "setting.refreshrate_numerator":"320001","setting.refreshrate_denominator":"1000"})
            if name==g.USER:
                values["cl_crosshairdot"]="true"
                values["cl_crosshair_length"]="2.50"
            lines=['"config"','{',*(f'\t"{k}"  "{v}"' for k,v in values.items()),'\t"sensitivity" "1.7"','}']
            self.before[name]=("\r\n".join(lines)+"\r\n").encode()
            (self.cfg/name).write_bytes(self.before[name])

    def simulate(self):
        for name,key,value in [(g.VIDEO,"setting.defaultres","1920"),
                               (g.VIDEO,"setting.fullscreen","0"),
                               (g.VIDEO,"setting.refreshrate_numerator","0"),
                               (g.VIDEO,"setting.refreshrate_denominator","0"),
                               (g.USER,"cl_crosshair_length","8"),
                               (g.USER,"cl_crosshairdot","false"),
                               (g.MACHINE,"spec_show_xray","0")]:
            self.update(name,key,value)

    def update(self,name,key,value):
        f=self.cfg/name
        f.write_bytes(g.patch(f.read_bytes(),key,value.encode()))

    def arm(self):
        with g.exclusive():
            token,_=self.guard._snapshot(True)
            self.simulate()
        return token

    def test_standalone_backup_not_armed(self):
        token=self.guard.backup()
        folder=self.guard.vault/token
        self.assertFalse(self.guard.pending.exists())
        self.assertEqual((folder/g.VIDEO).read_bytes(),self.before[g.VIDEO])
        self.assertNotIn(b"private",(folder/"manifest.json").read_bytes())
        self.assertFalse((folder/"localconfig.vdf").exists())
        with self.assertRaises(ValueError):
            self.guard.recover(token)

    def test_launch_digest_with_second_apps_tree(self):
        def section(name, content):
            body = b"\n".join(b"\t"+line for line in content.splitlines())
            return b'"'+name+b'"\n{\n'+body+b'\n}\n'
        game = section(b"730", b'"LaunchOptions" "-test"')
        other = section(b"apps", section(b"730", b'"LastPlayed" "1"'))
        def store(block):
            settings = section(b"Software", section(b"Valve", section(b"Steam", section(b"apps", block))))
            self.launch.write_bytes(section(b"UserLocalConfigStore", other+settings))
        store(game)
        self.assertEqual(g.launch_digest(self.base,"42"),g.sha(b"-test"))
        store(game+game)
        with self.assertRaises(ValueError):
            g.launch_digest(self.base,"42")
        store(section(b"123", b'"LaunchOptions" "-test"'))
        with self.assertRaises(ValueError):
            g.launch_digest(self.base,"42")

    def test_exception_unwinds(self):
        with self.assertRaisesRegex(RuntimeError,"render failed"):
            with self.guard.recording() as plan:
                self.assertIn("cl_crosshair_length 2.50",plan["leave"])
                self.assertEqual(plan["launch_args"],["-windowed","-w","1920","-h","1080"])
                self.assertEqual(self.before,self.guard.current("42"))
                self.simulate()
                raise RuntimeError("render failed")
        self.assertTrue(plan["result"]["exact"])
        self.assertFalse(self.guard.pending.exists())
        self.assertEqual(self.before,self.guard.current("42"))

    def test_process_terminated_without_finally(self):
        code="""
import os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import config_guard as g
g.active_user=lambda:0
guard=g.Guard(Path(sys.argv[2]),Path(sys.argv[3]))
with guard.recording():
    f=guard.config('42')/g.VIDEO
    f.write_bytes(g.patch(f.read_bytes(),'setting.defaultres',b'1920'))
    os._exit(37)
"""
        r=subprocess.run([sys.executable,"-I","-B","-c",code,SCRIPTS,self.base,self.work],timeout=20)
        self.assertEqual(r.returncode,37)
        current=self.guard.current("42")
        preview=self.guard.recover()
        self.assertEqual(preview["fields"],["setting.defaultres"])
        self.assertEqual(self.guard.current("42"),current)
        with self.assertRaises(ValueError):
            self.guard.backup()
        with self.assertRaises(ValueError):
            self.guard.recover("wrong-session")
        self.assertEqual(self.guard.current("42"),current)
        self.assertTrue(self.guard.recover(preview["session"])["exact"])

    def test_partial_recovery_retry(self):
        token=self.arm()
        replace=g.replace_if_same
        count=0
        def interrupt(*args):
            nonlocal count
            count+=1
            if count==2:
                raise PermissionError("busy")
            replace(*args)
        with patch.object(g,"replace_if_same",side_effect=interrupt),self.assertRaises(PermissionError):
            self.guard.recover(token)
        self.assertTrue(self.guard.pending.exists())
        self.assertEqual(self.before[g.VIDEO],(self.cfg/g.VIDEO).read_bytes())
        self.assertTrue(self.guard.recover(token)["exact"])

    def test_conflict_even_in_last_file_stops_before_writes(self):
        token=self.arm()
        self.update(g.MACHINE,"spec_show_xray","2")
        changed=self.guard.current("42")
        with self.assertRaisesRegex(ValueError,"冲突"):
            self.guard.recover(token)
        self.assertEqual(changed,self.guard.current("42"))
        self.assertTrue(self.guard.pending.exists())

    def test_external_edit_inside_and_outside_targets(self):
        token=self.arm()
        self.update(g.USER,"sensitivity","3")
        (self.cfg/g.KEYS).write_bytes(b"new binding")
        result=self.guard.recover(token)
        self.assertFalse(result["exact"])
        self.assertEqual(result["other_files"],[g.USER,g.KEYS])
        self.assertEqual((self.cfg/g.KEYS).read_bytes(),b"new binding")
        self.assertEqual((self.cfg/g.USER).read_bytes(),self.before[g.USER].replace(b'"1.7"',b'"3"'))

    def test_running_game(self):
        with patch.object(g,"game_closed",side_effect=ValueError("running")),self.assertRaises(ValueError):
            self.guard.backup()
        token=self.arm()
        changing=self.guard.current("42")
        with patch.object(g,"game_closed",side_effect=ValueError("running")),self.assertRaises(ValueError):
            self.guard.recover(token)
        self.assertEqual(self.guard.current("42"),changing)
        self.assertTrue(self.guard.pending.exists())

    def test_changed_account_or_launch(self):
        token=self.arm()
        changed=self.guard.current("42")
        self.active.return_value=99
        with self.assertRaises(ValueError):
            self.guard.recover(token)
        self.active.return_value=42
        self.launch.write_bytes(self.launch.read_bytes().replace(b"-test",b"-new"))
        with self.assertRaisesRegex(ValueError,"启动项"):
            self.guard.recover(token)
        self.assertEqual(changed,self.guard.current("42"))

    def test_ambiguity(self):
        secondary=self.guard.config("57")
        secondary.mkdir(parents=True)
        (secondary/g.VIDEO).write_bytes(self.before[g.VIDEO])
        with self.assertRaisesRegex(ValueError,"多个"):
            self.guard.backup()
        self.assertEqual(g.choose(self.base,"42"),"42")

    def test_corrupted_backup(self):
        token=self.arm()
        (self.guard.vault/token/g.USER).write_bytes(b"bad")
        changed=self.guard.current("42")
        with self.assertRaisesRegex(ValueError,"校验"):
            self.guard.recover(token)
        self.assertEqual(changed,self.guard.current("42"))

    def test_invalid_pointer(self):
        self.arm()
        self.guard.pending.write_text(json.dumps({"session":"../../invalid"}))
        with self.assertRaisesRegex(ValueError,"标记"):
            self.guard.recover()

    def test_duplicate_and_injected_convar(self):
        f=self.cfg/g.USER
        for raw in (self.before[g.USER]+b'"crosshair" "0"\n',
                    self.before[g.USER].replace(b'"2.50"',b'"1; quit"')):
            f.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.guard.backup()

    def test_pending_blocks_initialization_readiness(self):
        self.arm()
        cfg={k:str(self.root/"missing") for k in setup.PATHS}
        with patch.object(g.probes,"gpu",return_value=[]):
            report=setup.inspect(self.root,self.work,cfg,30,480)
        self.assertFalse(report["ready"])
        self.assertIn("pending",[c["id"] for c in report["checks"] if c["state"]=="missing"])

if __name__=="__main__":
    unittest.main()
