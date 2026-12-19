"""Connect capture evidence to D3 background masks, never planned cameras."""
import json
import projection_run
import projection as geo
import setup_env as setup
import storyboard
from cutlist import RATE,require


def prepare(data,local,plan,tl):
    data["motion"]=True
    shots={s["id"]:s for s in plan["shots"]}
    for source in data["sources"]:
        for part in source["parts"]:
            clip=tl["clips"][part["index"]-1]
            shot=shots[clip["shot"]]
            require(shot["kind"]==clip["kind"],"镜头类型不一致。")
            mode,keys=projection_run.evidence(local,plan,shot,clip)
            part["mask_mode"]="pov" if clip["kind"]=="pov" else mode
            if not keys:
                continue
            part["keys_digest"]=storyboard.digest(keys)
            actors=geo.tracks(shot)
            boxes=[]
            for n in range(clip["first"],clip["first"]+clip["count"]):
                state=geo.project(shot,actors,keys,clip["origin"]+n*RATE/clip["fps"])
                boxes.append([] if state.get("camera_held") else
                             [v["clipped"] for v in state.values() if isinstance(v,dict) and v.get("clipped")])
            part["boxes"]=boxes


def save(report,dest,geometry=None,occlusion=None):
    report.update(schema="cs2-motion/2",resolution=[480,270],local_grid=[32,18],
                  residual_order=["luma","chroma","edge","texture"])
    for c in report["clips"]:
        m=c["motion"]
        cursor=c["first"]
        for row in c["local"]["rows"]:
            require(0<row["gap"]<=c["fps"]//120 and row["raw"]==cursor+row["gap"],
                    "局部检测未覆盖连续的原片区间。")
            cursor=row["raw"]
        require(cursor==c["first"]+c["count"]-1,"局部检查漏帧。")
        raw=[r["raw"] for r in m["rows"]]
        require(raw[0]==c["first"] and raw[-1]==c["first"]+c["count"]-1
                and all(0<b-a<=c["fps"]//120 for a,b in zip(raw,raw[1:])),
                "运动采样时钟不连续。")
    import review_run
    review_run.save(report,dest,geometry,occlusion)
    setup.commit(dest/"motion.json",json.dumps(report,allow_nan=False,ensure_ascii=False,separators=(",",":")))
    from flow_view import page
    setup.commit(dest/"motion.html",page(report))
    print("运动检查",dest/"motion.html",flush=True)
