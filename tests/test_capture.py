import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import capture as c


def fixture(third=False):
    kind="runner" if third else "pov"
    keys=[dict(tick=t,xyz=[10,20,t-500],look_at=[0,0,5]) for t in (500,564)]
    shot=dict(id="S01",source="T01",kind=kind,fps=240,in_tick=500,out_tick=564,
              target="7",camera=dict(keys=keys,fov_hint=42))
    take=dict(id="T01",shots=["S01"],kind=kind,target="7",start_tick=470,end_tick=590,fps=240)
    return dict(schema="cs2-capture-plan/1",capture=dict(size=[1920,1080]),tick_rate=64,
                player=dict(name='A";quit',id="7"),sha256="a"*64,shots=[shot],takes=[take])


SIM=r"""
let tick=0,mode=2,cmds=[],lines=[],frame,view;
const player={isPlayerController:()=>true,getSanitizedPlayerName:()=> 'a";quit'};
const pawn={getObserverMode:()=>mode,getObserverTargetHandle:()=>3};
const mirv={
 events:{clientFrameStageNotify:{on:(id,f)=>frame=f},cViewRenderSetupView:{on:(id,f)=>view=f}},
 getEntityFromSplitScreenPlayer:()=>({getPlayerPawnHandle:()=>2}),
 getEntityFromIndex:i=>({1:player,2:{...pawn,isPlayerController:()=>false},
             3:{getPlayerControllerHandle:()=>1,isPlayerController:()=>false}})[i],
 getHandleEntryIndex:x=>x,isPlayingDemo:()=>true,getDemoTick:()=>tick,getDemoTime:()=>tick/64,
 message:x=>lines.push(x),exec:x=>{cmds.push(x); if(x==="spec_mode 4")mode=4;}
};
"""
DRIVE=r"""
for(tick=0;tick<680;tick++){
 frame({isBefore:false});
 if(view)for(let i=0;i<(tick%4===0?3:4);i++)view();
}
console.log(JSON.stringify([cmds,lines.join("")]));
"""


class Capture(unittest.TestCase):
    def test_verified_playback_copy_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root/"takes"/"S04-CINE123456789abc"
            folder.mkdir(parents=True)
            original, copy = root/"input.dem", folder/"match.dem"
            raw = folder/"video.mp4"
            original.write_bytes(b"demo")
            copy.write_bytes(b"demo")
            raw.write_bytes(b"raw")
            config = dict(exact=True, restored=True, launch_match=True, pending=False)
            report = dict(config=config, source={"frames":100}, preview={"frames":50},
                          sha256=c.fingerprint(original))
            stat = copy.lstat()
            def release():
                return c.release_demo_copy(root,folder,original,stat,report)
            for key in config:
                config[key] = not config[key]
                self.assertFalse(release())
                config[key] = not config[key]
            for key in ("source", "preview"):
                value = report.pop(key)
                self.assertFalse(release())
                report[key] = value
            pending = root/"guard"/"pending.json"
            pending.parent.mkdir()
            pending.touch()
            self.assertFalse(release())
            pending.unlink()
            self.assertFalse(c.release_demo_copy(root, folder.parent, original, stat, report))
            self.assertFalse(c.release_demo_copy(root, folder, original, raw.lstat(), report))
            self.assertFalse(c.release_demo_copy(root, folder, copy, stat, report))
            original.unlink()
            self.assertFalse(release())
            original.write_bytes(b"different")
            self.assertFalse(release())
            original.write_bytes(b"demo")
            copy.write_bytes(b"other")
            self.assertFalse(release())
            stat = copy.lstat()
            self.assertFalse(release())
            copy.write_bytes(b"demo")
            stat = copy.lstat()
            self.assertTrue(release())
            self.assertFalse(copy.exists())
            self.assertEqual(original.read_bytes(), b"demo")
            self.assertEqual(raw.read_bytes(), b"raw")

    def test_bounds(self):
        self.assertEqual(c.job(fixture(),"S01")["end"],565)
        self.assertEqual(c.job(fixture(),"T01")["begin"],470)
        for key in ["S00","S01;quit","*","T99"]:
            with self.assertRaises(ValueError):
                c.job(fixture(),key)

    def test_reject_bad_inputs(self):
        for value in [float("nan"),True,"90;quit",999999]:
            p=fixture(True)
            p["shots"][0]["camera"]["keys"][0]["xyz"][1]=value
            with self.assertRaises(ValueError):
                c.job(p,"S01")
        with self.assertRaises(ValueError):
            c.job(fixture(True),"S01",dict(sha256="0"*64))
        with self.assertRaises(ValueError):
            c.game_path(Path("C:/folder;quit/demo"))

    def test_capture_opt_in(self):
        with patch.object(c,"capture") as capture,patch.object(sys,"argv",["test","p","d","--shot","S01"]):
            self.assertEqual(c.main(),0)
            self.assertFalse(capture.call_args.args[0].record)

    def test_tail_jump(self):
        stable=bytes([120])*576*8
        self.assertFalse(c.tail_jump(stable))
        self.assertTrue(c.tail_jump(stable+bytes([30])*576))
        self.assertFalse(c.tail_jump(stable+bytes([118])*576))
        self.assertFalse(c.tail_jump(bytes([30])*576+stable))

    def test_trace_required(self):
        with self.assertRaises(ValueError):
            c.trace("X START 500\nX STOP 565\n","X",c.job(fixture(),"S01"))

    def simulate(self,third,missing=False):
        if not shutil.which("node"):
            self.skipTest("JS simulation needs Node")
        data=c.job(fixture(third),"S01")
        if missing:
            data["name"]="unknown"
        js=c.script(data,dict(enter="spec_show_xray 0",leave="spec_show_xray 1"),Path("C:/cine/test"),"TEST")
        proc=subprocess.run(["node","-"],input=(SIM+js+DRIVE).encode(),capture_output=True,timeout=10,check=True)
        cmds,log=json.loads(proc.stdout)
        self.assertEqual(cmds[-1],"quit")
        self.assertNotIn('";quit',"".join(cmds))
        if missing:
            self.assertNotIn("mirv_streams record start",cmds)
            self.assertIn("ABORT",log)
        else:
            self.assertEqual(cmds.count("mirv_streams record start"),1)
            self.assertEqual(cmds.count("mirv_streams record end"),1)
            self.assertIn("spec_show_xray 1",cmds[-2])
            c.trace(log,"TEST",data)

    def test_pov(self):
        self.simulate(False)

    def test_camera(self):
        self.simulate(True)

    def test_missing(self):
        self.simulate(False,True)
