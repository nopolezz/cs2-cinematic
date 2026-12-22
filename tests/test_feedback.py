"""Offline 03-D regression with isolated stores and simulated review manifests."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/".agents/skills/cs2-cinematic/scripts"))
import feedback as fb
import feedback_evidence as ev
import lessons
import problems
import project
import project_files as files
import storyboard as sb
import techniques
import test_movie
import test_project
import test_techniques as fixtures


class Feedback(unittest.TestCase):
    def setUp(self):
        self.p=test_project.Projects()
        self.p.setUp()
        self.addCleanup(self.p.doCleanups)
        self.root=self.p.root
        self.store=self.root/"private"
        self.state=self.p.make()
        self.data=lessons.empty()

    def cli(self,*cmd):
        return fb.run([*cmd,"--store",str(self.store)],self.root)

    def test_classification_and_ignore(self):
        for note in ("这版整体我比较满意了","可以，继续","整片通过","允许再补拍一条","这次不要记录我喜欢什么",
                     "启动游戏","账号密码","登录一下","https://localhost","D:\\temp\\project"):
            self.assertIsNone(fb.record(self.state,self.data,note),note)
        for note,kind in (("墙壁挡住头部","fault"),("这个切入有点生硬","refine"),
                          ("能不能飞到三楼","idea"),("这个跟拍很自然","praise"),
                          ("更喜欢连续第一视角","taste"),("以后默认多用越肩","default")):
            self.assertEqual(lessons.classify(note),kind)
        self.assertEqual(len(self.data["records"]),0)

    def test_default_is_scoped_and_reversible(self):
        state=self.state
        file=project.location(self.root,state["id"])
        before=file.read_bytes()
        args=["add",state["id"],"--expect","1","--note","以后连杀优先保留转移",
              "--technique","rapid","--policy","prefer","--scope","mode","--when","quick"]
        key=self.cli(*args)["id"]
        self.assertEqual(key,self.cli(*args)["id"])
        self.assertEqual(self.cli("status")["total"],1)
        self.assertFalse(self.cli("status","--mode","B")["defaults"])
        self.assertEqual(self.cli("status","--mode","A")["defaults"][0]["id"],key)
        self.cli("disable",key)
        self.assertFalse(self.cli("show",key)["active"])
        self.cli("restore",key)
        self.assertTrue(self.cli("show",key)["active"])
        self.assertEqual(before,file.read_bytes())
        self.assertFalse(any(p.suffix in (".mp4",".html",".dem",".wav") for p in self.store.rglob("*")))
        self.assertNotIn(str(self.root),str(lessons.load(self.store)))
        self.p.change("note","继续")
        with self.assertRaises(ValueError):
            self.cli(*args)

    def test_no_implicit_or_inconsistent_preference(self):
        for text in ("这次优先第一人称","以后考虑用快速连杀","以后不要再用快速连杀",
                     "以后默认开吗？","只在这一段用快速连杀","我喜欢这条镜头"):
            with self.assertRaises(ValueError):
                fb.record(self.state,self.data,text,technique="rapid",scope="global",policy="prefer")
        with self.assertRaises(ValueError):
            fb.record(self.state,self.data,"以后默认用这个",scope="map",policy="guide")
        with self.assertRaises(ValueError):
            fb.record(self.state,self.data,"以后默认用这个",scope="event",policy="guide")
        with self.assertRaises(ValueError):
            fb.record(self.state,self.data,"以后默认用这个",scope="global",policy="prefer",technique="missing")
        key=fb.record(self.state,self.data,"以后默认少用反打",technique="countercut",scope="map",
                      target="P01",policy="avoid")
        self.assertFalse(lessons.active(self.data,"A","arena1"))
        self.assertEqual(lessons.active(self.data,"C","arena0")[0]["id"],key)

    def test_preference_rank_and_authority(self):
        p=fixtures.plan()
        board,orig=fixtures.run(p)
        self.assertEqual(board,fixtures.run(p,preferences=lessons.view(self.data,"B",p["map"]))[0])
        a=fb.record(self.state,self.data,"以后优先保留转移",scope="event",when="quick",
                    technique="rapid",policy="prefer")
        def run(**kwargs):
            return fixtures.run(p,preferences=lessons.view(self.data,"B",p["map"]),**kwargs)
        _,report=run()
        row=next(r for r in report["events"] if r["slot"]=="fight")
        c=next(c for c in row["candidates"] if c["id"]=="rapid")
        self.assertEqual((c["decision"],c["bias"]),(a,6))
        b=fb.record(self.state,self.data,"以后不要用连杀转移",scope="event",when="quick",
                    technique="rapid",policy="exclude")
        self.assertNotIn("rapid",fixtures.choices(run()[1]))
        self.assertIn("rapid",fixtures.choices(run(context={"prefer":["rapid"]})[1]))
        self.assertNotIn("rapid",fixtures.choices(run(context={"exclude":["rapid"]})[1]))
        self.assertEqual(run(previous=board)[0]["shots"],board["shots"])
        lessons.toggle(self.data,b,False)
        self.assertEqual(lessons.active(self.data,"B")[0]["id"],a)
        lessons.toggle(self.data,a,False)
        self.assertEqual((board,orig),run())

    def test_distinct_approved_projects_only(self):
        keys=[]
        for _ in range(2):
            self.p.make()
            state=self.p.change("review",str(self.p.video))
            for i in range(2):
                k=fb.record(state,self.data,"我更喜欢保留连杀转移"+str(i),policy="prefer",technique="rapid")
                keys.append(k)
            with self.assertRaises(ValueError):
                fb.finish(state,self.data)
            self.assertFalse(lessons.suggestions(self.data))
            state=self.p.change("approve-cut","这版可以")
            fb.finish(state,self.data)
            self.assertFalse(fb.finish(state,self.data))
        self.assertEqual(lessons.suggestions(self.data)[0]["projects"],2)
        self.assertFalse(lessons.active(self.data,"A"))
        self.assertFalse(lessons.view(self.data,"A",None)["instances"])
        for k in keys[-2:]:
            lessons.toggle(self.data,k,False)
        self.assertFalse(lessons.suggestions(self.data))

    def test_delivery_is_not_consent(self):
        state=self.p.change("delivery",str(self.p.video))
        key=self.cli("add",state["id"],"--expect","2","--note","越肩有点生硬")["id"]
        self.cli("sync",state["id"],"--expect","2")
        self.assertFalse(self.cli("show",key)["results"])
        for args in ([],["--confirmed-delivery","wrong"]):
            with self.assertRaises(ValueError):
                self.cli("finish",state["id"],"--expect","2",*args)
        self.cli("finish",state["id"],"--expect","2","--confirmed-delivery",state["delivery"]["sha256"])
        self.assertEqual(self.cli("show",key)["results"][0]["level"],1)

    def test_change_hook_and_recoverable_store_failure(self):
        with patch.object(project.setup,"ROOT",self.root),patch.object(lessons,"path",return_value=self.store/"log.json"):
            def update(n,action,text):
                with redirect_stdout(StringIO()) as sink:
                    project.main(["update",self.state["id"],"--expect",str(n),action,text],self.root)
                return json.loads(sink.getvalue())
            k=update(1,"change","这次衔接不自然")["learning"]["added"][0]
            self.assertEqual(self.cli("show",k)["record"]["change"],"R2")
            saved=lessons.path().read_bytes()
            lessons.path().write_text("{}",encoding="utf-8")
            with self.assertRaises(ValueError):
                lessons.load()
            self.assertIn("learning_pending",update(2,"change","这里有穿模"))
            self.assertEqual(lessons.path().read_text(encoding="utf-8"),"{}")
            lessons.path().write_bytes(saved)
            self.cli("sync",self.state["id"],"--expect","3")
            self.assertEqual(self.cli("status")["total"],2)
            update(3,"resolve","R2")
            update(4,"resolve","R3")
            update(5,"review",str(self.p.video))
            update(6,"approve-cut","本版通过")
            self.assertEqual(len(self.cli("show",k)["results"]),1)
            self.assertFalse(self.cli("sync",self.state["id"],"--expect","7"))

    def film(self,number,**options):
        recipe=options.get("recipe",{})
        r=test_movie.combine(recipe)
        state=self.state
        r["recipe"]=recipe
        r["checks"]={}
        for s in r["sections"]:
            label=s["id"]
            board=self.root/(label+".json")
            board.write_text('{"shots":[{"id":"S01"}]}',encoding="utf-8")
            state["clips"][label].update(board=dict(files.reference(board,{".json"}),digest=s["board"]),
                demo=s["demo"],round=s["round"],order=["S01"])
            r["checks"][label]=dict(conformance="pass",source=options.get("status","pass"),shots="pass")
        folder=self.root/(str(number)*64+"-1080")
        folder.mkdir()
        file=folder/"highlight.mp4"
        file.write_bytes(("simulated review "+str(number)).encode())
        ref=files.reference(file,{".mp4"})
        q=dict(project=state["id"],movie=ref["sha256"],timeline=sb.digest(r),sync=sb.digest({}),
               decode="pass",cut=str(number)*64,size=[1920,1080])
        q["seal"]=sb.digest(q)
        for name,data in (("recipe",recipe),("timeline",r),("sync",{}),("qc",q)):
            (folder/(name+".json")).write_text(json.dumps(data),encoding="utf-8")
        state.update(review=ref,approved_cut=ref["sha256"] if options.get("ok") else None)
        return r,file

    def test_local_scope_and_sealed_evidence(self):
        r,path=self.film(1)
        state=self.state
        self.assertEqual(ev.locate(state,r,"all","0：02.000"),("P02/S01",240))
        self.assertEqual(ev.locate(state,r,"P01",kill=1),("P01/S01",120))
        self.assertEqual(ev.locate(state,r,"all",kill=2),("P02/S01",360))
        for args in (("all","0:04"),("P01","0:02"),("all","0:61"),("P03",None)):
            with self.assertRaises(ValueError):
                ev.locate(state,r,*args)
        k=fb.record(state,self.data,"0:01.50 切出太快遮挡击杀",rule="CAM-001",technique="clean")
        self.assertEqual(self.data["records"][k]["frame"],180)
        self.film(2,recipe={"shots":{"P01/S01":{"extend":36}}},ok=True)
        self.assertEqual(fb.finish(state,self.data)["compared"],1)
        p=fb.details(self.data,k)["results"][0]
        self.assertEqual((p["level"],p["evidence"],p["diff"]),(3,"E2",["timing"]))
        with self.assertRaises(ValueError):
            fb.finish(state,self.data,verify=k,comment="这版整体不错")
        fb.finish(state,self.data,verify=k,comment="这个留镜效果很好")
        p=fb.details(self.data,k)["results"][0]
        self.assertEqual((p["level"],p["evidence"]),(4,"E3"))
        self.assertEqual(len(lessons.view(self.data,"A","arena0")["instances"]),1)
        with lessons.edit(self.store) as data:
            data.update(self.data)
        for mod,key in ((techniques,"clean"),(problems,"CAM-001")):
            self.assertEqual(mod.run(["show",key,"--store",str(self.store)])["feedback"][0]["id"],k)
        lessons.toggle(self.data,k,False)
        self.assertFalse(lessons.view(self.data,"A","arena0")["instances"])

    def test_no_new_evidence_for_unrelated_or_unchecked_changes(self):
        self.film(1)
        k=fb.record(self.state,self.data,"镜头穿墙",target="P01/S01",technique="close",rule="CAM-001")
        self.film(2,ok=True,recipe={"music_db":-11})
        fb.finish(self.state,self.data)
        self.assertEqual(fb.details(self.data,k)["results"][0]["level"],1)
        self.film(3,ok=True,status="review",recipe={"joins":{"P01/S01":"whip"}})
        fb.finish(self.state,self.data)
        self.assertEqual(fb.details(self.data,k)["results"][-1]["level"],2)
        with self.assertRaises(ValueError):
            fb.finish(self.state,self.data,verify=k,comment="越肩很棒")
        self.assertFalse(lessons.view(self.data,"A","arena0")["instances"])

    def test_tampered_sidecar_and_wrong_board(self):
        _,path=self.film(1)
        other=deepcopy(self.state)
        other["clips"]["P01"]["board"]["digest"]="wrong"
        with self.assertRaises(ValueError):
            fb.record(other,self.data,"机位太快",at="0:01")
        path.with_name("sync.json").write_text('{"changed":true}',encoding="utf-8")
        with self.assertRaises(ValueError):
            fb.record(self.state,self.data,"这个镜头太快",at="0:01")
        self.assertFalse(self.data["records"])

    def test_suggestions_need_clear_adoption_after_archive(self):
        for _ in range(2):
            self.p.make()
            state=self.p.change("review",str(self.p.video))
            fb.record(state,self.data,"更喜欢保留转移",policy="prefer",technique="rapid",when="quick")
            fb.finish(self.p.change("approve-cut","本版通过"),self.data)
        with lessons.edit(self.store) as tmp:
            tmp.update(self.data)
        key=self.cli("status")["pending"][0]["id"]
        for msg in ("可以继续","这次这样做","以后不要这种镜头"):
            with self.assertRaises(ValueError):
                self.cli("adopt",key,"--note",msg)
        decision=self.cli("adopt",key,"--note","以后连续击杀都优先保留转移")
        self.assertFalse(self.cli("status")["pending"])
        self.assertFalse(self.cli("status","--mode","B")["defaults"])
        self.assertEqual(self.cli("status","--mode","A")["defaults"][0]["when"],"quick")
        self.cli("disable",decision["id"])
        self.assertEqual(self.cli("status")["pending"][0]["id"],key)

    def test_enrichment_of_change_and_sync_after_interrupt(self):
        self.film(1)
        state=self.state
        event=project.apply(state,"change","第二杀推镜太急","P02","S01","待核实")
        change=event["change"]["id"]
        state["history"].append(dict(**event,action="change",revision=2))
        state["revision"]=2
        first=fb.sync(state,self.data)["added"][0]
        linked=fb.record(state,self.data,"第二杀的推镜不自然",change=change,kill=1,technique="impact")
        self.assertEqual([r["id"] for r in lessons.live(self.data)],[linked])
        self.assertEqual(self.data["records"][linked]["frame"],360)
        self.assertEqual(self.data["records"][first]["before"],self.data["records"][linked]["before"])
        self.assertFalse(fb.sync(state,self.data)["added"])
        with self.assertRaises(ValueError):
            fb.record(state,self.data,"这里要微调",change=change,target="P01/S01")
        with self.assertRaises(ValueError):
            fb.finish(state,self.data)

    def test_only_targeted_verified_praise_and_not_audio_fix_by_focus(self):
        self.film(1,ok=True)
        state=self.state
        k=fb.record(state,self.data,"第二杀的推镜很自然",technique="impact",kill=2)
        issue=fb.record(state,self.data,"第一枪拖音",rule="SOUND-001",kill=1)
        fb.finish(state,self.data)
        self.assertEqual(fb.details(self.data,k)["results"][0]["level"],3)
        with self.assertRaises(ValueError):
            fb.finish(state,self.data,verify=k,comment="推镜不是很好")
        self.assertEqual(fb.finish(state,self.data,verify=k,comment="这里的推镜很自然")["verified"],1)
        self.film(2,ok=True,recipe={"shots":{"P01/S01":{"push":.08}}})
        fb.finish(state,self.data)
        self.assertEqual(fb.details(self.data,issue)["results"][-1]["level"],1)
        self.assertEqual(fb.details(self.data,k)["results"][-1]["level"],1)
        with self.assertRaises(ValueError):
            fb.finish(state,self.data,verify=issue,comment="枪声很自然")
        self.assertFalse(lessons.active(self.data,"A"))

    def test_pending_directions_and_modes_are_independent(self):
        for mode,policy in (("B","prefer"),("A","prefer"),("B","avoid"),("A","avoid")):
            self.p.make(mode,music=str(self.p.music),ideas="自动设计")
            self.p.change("design","模拟方案")
            self.p.change("approve-design","模拟确认")
            state=self.p.change("review",str(self.p.video))
            fb.record(state,self.data,"偏好调整"+policy,technique="rapid",policy=policy)
            fb.finish(self.p.change("approve-cut","模拟确认"),self.data)
            self.assertFalse(lessons.suggestions(self.data))

    def test_current_risk_keeps_manual_status_and_compact_guide(self):
        p=fixtures.plan()
        k=fb.record(self.state,self.data,"以后连杀优先用反打重播",scope="global",technique="replay",policy="prefer")
        g=fb.record(self.state,self.data,"以后用真实枪声",scope="global",policy="guide")
        prefs=lessons.view(self.data,"B",p["map"])
        _,report=fixtures.run(p,preferences=prefs)
        self.assertIn(g,report["preferences"])
        self.assertNotIn("replay",fixtures.choices(report))
        self.assertTrue(all("review" in c for r in report["events"] for c in r["candidates"]
                            if c.get("decision")==k))
