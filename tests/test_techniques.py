"""03-A/B use only local synthetic notes and plans. Never use a private style store."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import archive
import storyboard as sb
import technique_events as events
import technique_library as library
import technique_match as tm
import techniques
from test_camera_motion import fixture


def plan(ticks=(532,592,628)):
    p=fixture()
    p.update(events=[],kills=[],team=2,flashes=[],objectives=[],clutch=None)
    s,t=p["shots"][-1],p["takes"][-1]
    p.update(shots=[],takes=[])
    for i,tick in enumerate(ticks,1):
        name,sid=f"T{i:02}",f"S{i:02}"
        p["kills"].append(dict(tick=tick,attacker=dict(id="7",team=2,position=[0,0,0]),
                               actor=dict(id=str(i+20),team=3,position=[450,0,0]),
                               weapon="usp_silencer",headshot=True))
        p["shots"].append(dict(s,id=sid,source=name,in_tick=tick-90,out_tick=tick+60,
                               event_tick=tick,kill_ticks=[tick],protect_cut=[tick-8,tick+15]))
        p["takes"].append(dict(t,id=name,shots=[sid],start_tick=tick-100,end_tick=tick+80))
    return p


EMPTY={"cases":{},"films":{}}


def run(p,mode="B",**kw):
    return tm.suggest(p,mode,index=EMPTY,**kw)


def choices(r):
    return [e["applied"] for e in r["events"] if e["applied"]]


class Archives(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root=Path(work.name)
        self.store=self.root/"private"
        self.dest=self.store/library.FOLDER
        self.dest.mkdir(parents=True)
        self.movie=self.root/"film.mp4"
        self.movie.write_bytes(b"test binding only")
        self.folder=self.store/"成片经验"/"film"
        self.folder.mkdir(parents=True)
        self.md=self.folder/"拍摄与剪辑手册.md"
        self.md.write_text("|0:00.00|R|第一段|\n|0:00.05|R|裁短|\n",encoding="utf8")
        (self.folder/"技术手法.md").write_text("## 参考",encoding="utf8")
        digest=archive.digest(self.movie)
        data=dict(schema="style-notes/2",fps=120,camera_keys=["fov","roll"],
                  edit=[[0,6,"R"],[6,9,"R"]],master=dict(file=self.movie.name,frames=9,
                       sha256=digest,bytes=self.movie.stat().st_size),
                  curves={"R":dict(camera="R2",fps=240,source_frame_edges=list(range(0,13,2)))},
                  camera={"R2":dict(keys=[[0]*7+[66,9]])})
        (self.folder/"镜头参数.json").write_text(json.dumps(data),encoding="utf8")
        self.map=self.dest/library.MAP
        self.map.write_text(json.dumps({digest:[[1,2,["precision","pov"],"example"]]}),encoding="utf8")

    def test_store_optional_and_portable(self):
        self.assertEqual(library.load(self.store),EMPTY)
        d=library.catalog()
        self.assertEqual(len(d["groups"]),8)
        self.assertEqual(d["parts"]["weapon"]["level"],1)
        self.assertEqual(d["recipes"]["sniper"]["level"],2)
        self.assertTrue(all("weapon" not in r["steps"] for r in d["recipes"].values()))

    def test_index_uses_actual_angle_and_does_not_duplicate_a_trim(self):
        x=library.build(self.store,[self.movie])
        self.assertEqual(x,library.load(self.store))
        a,b=x["films"]["film"]["edits"]
        self.assertEqual((a["camera"],b["camera"]),("R2","R2"))
        self.assertEqual(a["speed"],[1,1,1])
        self.assertEqual(a["fov"],[66,66,66])
        self.assertNotIn("speed",b)
        self.assertEqual(len(x["cases"]["precision"]),1)
        self.assertEqual(library.examples(x,"precision")[0]["frames"],[0,9])
        self.assertFalse(list(self.store.rglob("*.mp4")))
        self.assertEqual(x,library.build(self.store,[self.movie]))

    def test_master_mismatch_and_stale_notes_fail_closed(self):
        library.build(self.store,[self.movie])
        old=(self.dest/library.FILE).read_bytes()
        self.movie.write_bytes(b"replaced")
        with self.assertRaises(ValueError):
            library.build(self.store,[self.movie])
        self.assertEqual(old,(self.dest/library.FILE).read_bytes())
        self.md.write_text("changed",encoding="utf8")
        with self.assertRaises(ValueError):
            library.load(self.store)

    def test_no_overwrite_foreign_or_invalid_guidance(self):
        out=self.dest/library.FILE
        out.write_text("{}",encoding="utf8")
        with self.assertRaises(ValueError):
            library.build(self.store,[self.movie])
        self.assertEqual(out.read_text(),"{}")
        for row in ([1,2,["not_a_technique"],"bad"],[1,3,["pov"],"bad"]):
            self.map.write_text(json.dumps({archive.digest(self.movie):[row]}),encoding="utf8")
            with self.assertRaisesRegex(ValueError,"经验对照"):
                library.build(self.store,[self.movie])

    def test_cli_json_only_immutable_saved_pair(self):
        f=self.root/"plan.json"
        f.write_text(json.dumps(plan()),encoding="utf8")
        cmd=["suggest",str(f),"--mode","B","--store",str(self.store),"--cs2",str(self.root)]
        self.assertIsNone(techniques.run(cmd)["storyboard"])
        cmd.extend(["--out",str(self.root/"output")])
        first=techniques.run(cmd)
        self.assertEqual(first,techniques.run(cmd))
        path=Path(first["storyboard"])
        self.assertFalse(list(self.root.rglob("*.html")))
        sb.check(plan(),sb.read(path))
        report=path.with_name("recommendations.json")
        self.assertEqual(sb.read(report)["board_digest"],sb.read(path)["digest"])
        report.write_text("modified",encoding="utf8")
        with self.assertRaises(ValueError):
            techniques.run(cmd)
        self.assertEqual(report.read_text(),"modified")


class Matching(unittest.TestCase):
    def test_quick_headshots_do_not_split_across_pov_shots(self):
        for mode in "ABC":
            p=plan()
            before=deepcopy(p)
            board,r=run(p,mode)
            self.assertEqual(p,before)
            self.assertEqual((board,r),run(p,mode))
            self.assertEqual(choices(r),["precision"])
            self.assertEqual(r["events"][0]["kills"],[532,592,628])
            self.assertTrue(all(s["post"]["focus"]["push"]==.043 for s in board["shots"]))
            self.assertTrue(all(board["graphics"][k] is None for k in ("title","card")))
            self.assertEqual([t for s in board["shots"] for t in s["protection"]["ticks"]],[532,592,628])

    def test_beat_changes_choice_but_cannot_invent_a_headshot(self):
        p=plan()
        def select(beat):
            return run(p,context=dict(beats={"592":beat},plan_digest=sb.digest(p)))[1]
        self.assertEqual(choices(select("drive")),["rapid"])
        self.assertEqual(choices(select("strong")),["precision"])
        p["kills"][0]["headshot"]=False
        self.assertNotIn("precision",choices(select("strong")))
        self.assertEqual(choices(run(p,context=dict(prefer=["precision"]))[1]),["rapid"])

    def test_real_clock_and_manual_fpv_boundaries(self):
        p=plan((532,1072))
        r=run(p)[1]
        gap=next(x for x in r["events"] if x["slot"]=="gap")
        self.assertIn("long_gap",gap["tags"])
        self.assertFalse(gap["applied"])
        self.assertTrue(next(c for c in gap["candidates"] if c["id"]=="chase")["review"])
        p["events"]=[dict(kind="player_death",tick=t,elapsed=i) for t,i in ((532,8),(1072,44))]
        self.assertNotIn("long_gap",next(e for e in events.extract(p,{}) if e["slot"]=="gap")["tags"])

    def test_user_constraints_no_unknown_beats_or_foreign_plan(self):
        p=plan()
        self.assertEqual(choices(run(p,context=dict(exclude=["precision"]))[1]),["rapid"])
        self.assertEqual(choices(run(p,context=dict(prefer=["clean"]))[1]),["clean"])
        for ctx in (dict(beats={"532":"drive"}),dict(plan_digest=sb.digest(p),beats={"509":"drive"}),
                    dict(exclude=["precision"],prefer=["precision"]),dict(prefer=["none"]),
                    dict(pov_only="yes"),dict(plan_digest="b"*64),dict(exec="launch")):
            with self.assertRaises(ValueError):
                run(p,context=ctx)

    def test_no_auto_replace_authored_board(self):
        p=plan()
        brief={"shots":{"S01":{"purpose":"留住拉枪","locks":["不插镜"]}}}
        board,r=run(p,brief=brief)
        self.assertFalse(choices(r))
        self.assertEqual(run(p,previous=board)[0],board)
        new,r=run(p,previous=board,brief={"shots":{"S03":{"action":"保留尾声"}}})
        self.assertEqual(new["parent"],board["digest"])
        self.assertEqual(new["shots"][0]["locks"],["不插镜"])
        self.assertFalse(choices(r))
        p["round"]=3
        with self.assertRaises(ValueError):
            run(p,previous=board)

    def test_disabled_all_uses_protected_pov(self):
        p=plan()
        board,r=run(p,context=dict(exclude=list(library.catalog()["recipes"])))
        self.assertFalse(choices(r))
        self.assertEqual(len(r["active"]),3)
        self.assertTrue(all(s["level"]=="required" and s["protection"] for s in board["shots"]))

    def test_trade_needs_same_enemy_and_teammate(self):
        p=plan((532,))
        e=dict(kind="player_death",tick=510,actor=dict(id="25",team=2),attacker=dict(id="21"))
        p["events"]=[e]
        self.assertIn("trade",events.extract(p,{})[0]["tags"])
        self.assertNotIn("cover_fire",choices(run(p,"C")[1]))
        for other in (dict(e,tick=300),dict(e,attacker=dict(id="22")),dict(e,actor=dict(id="25",team=3))):
            p["events"]=[other]
            self.assertNotIn("trade",events.extract(p,{})[0]["tags"])

    def test_flash_needs_impact_and_matching_blind_victim(self):
        p=plan()
        s=dict(kind="flash_low",target="12",point=[1,2,3],event_tick=101)
        p["flashes"]=[dict(tick=101,position=s["point"],victims=[dict(id="12",seconds=1.2)])]
        self.assertIn("blind",events.insert_tags(p,s))
        for bad in (dict(s,point=None),dict(s,target="13"),dict(s,event_tick=103)):
            self.assertNotIn("blind",events.insert_tags(p,bad))
        p["flashes"][0]["victims"][0]["seconds"]=0
        self.assertNotIn("blind",events.insert_tags(p,s))

    def test_immediate_death_preserves_confirmation_and_removes_postmortem(self):
        p=plan((532,596))
        p["events"]=[dict(kind="player_death",tick=609,actor=dict(id="7"))]
        board,r=run(p)
        self.assertEqual(r["death_cut"]["trim"],[565,612])
        self.assertNotIn("tail",choices(r))
        self.assertEqual(board["shots"][-1]["post"]["trim"],[565,612])
        self.assertNotIn("release",r["events"][0]["tags"])

    def test_missing_tracks_and_unverified_maps_never_autoselect(self):
        p=fixture()
        s,hit=p["shots"]
        s.update(priority="B",kind="shoulder",event_tick=548)
        p["takes"][0]["kind"]="shoulder"
        hit.update(event_tick=548,kill_ticks=[548],protect_cut=[540,563])
        p["kills"]=[dict(tick=548)]
        out=run(p)[1]
        self.assertEqual(out["active"],["S02"])
        self.assertIn("无导航数据",out["events"][0]["camera"]["warnings"])
        s["tracks"]=[]
        self.assertIn("轨迹缺失",run(p)[1]["events"][0]["reason"])
        self.assertEqual(run(p,context={"pov_only":True})[1]["active"],["S02"])

    def test_different_musical_and_narrative_preferences(self):
        p=plan((532,1072))
        ctx=dict(landings=[693],plan_digest=sb.digest(p),beats={"532":"strong"})
        def gap(mode):
            e=next(e for e in run(p,mode,context=ctx)[1]["events"] if e["slot"]=="gap")
            return [x["id"] for x in e["candidates"]]
        self.assertEqual(gap("A"),["compress"])
        self.assertEqual(gap("B")[0],"stepcut")
        self.assertIn("chase",gap("C"))
