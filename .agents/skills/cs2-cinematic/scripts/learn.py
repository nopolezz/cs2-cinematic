"""Local reference learning. Run with --help for modes. No game or account needed."""
import argparse
import hashlib
from pathlib import Path
from datetime import datetime
import re
import sys
import json
import subprocess as sp
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parent))
import setup_env as setup
import style_profile as profiles

def store_path(custom=None):
    marker=setup.checked(setup.ROOT/".local"/"style-store.txt")
    store=custom or (Path(marker.read_text(encoding="utf-8-sig").strip()) if marker.is_file() else setup.ROOT.parent/"CS2-Styles")
    root=store.resolve()
    if str(root).startswith("\\\\") or root.is_relative_to(setup.ROOT):
        raise ValueError("个人风格库请选择项目源码目录以外的本机路径")
    return root

def child(root,name):
    if not isinstance(name,str) or not re.fullmatch(r"[\w -]{1,64}",name) or name.strip()!=name or Path(name).is_reserved():
        raise ValueError("库名称请用文字、数字、空格、下划线或短横线")
    result=setup.checked(root/name)
    if result.resolve().parent!=root.resolve():raise ValueError("库路径异常")
    return result

def assemble(folder,notes):
    from style_scan import save
    import style_view
    entries={}
    if not notes.get("sources") or not notes.get("rules") or not notes["name"].strip():
        raise ValueError("需要片源、名称和经检查的剪辑规则")
    if (folder/"profile.json").exists():raise ValueError("该版本已经入库，请新建版本")
    for k in notes["sources"]:
        d=child(folder,k)
        entries[k]=profiles.read(d/("scan.json" if (d/"scan.json").exists() else "detail.json"))
        style_view.item(d)
    p=dict(schema="cs2-style/1",name=notes["name"],rules=profiles.validate_rules(notes["rules"]),
           sources={k:d["source"]["sha256"] for k,d in entries.items()})
    for rule in p["rules"]:
        key,a,b=rule["evidence"]
        d=entries[key]
        if not d["start"]<=a<b<=d["end"]:raise ValueError("规则证据越出原片区间")
        rule["level"]=1
        rule.pop("image",None)
        if d.get("sheets"):
            ids=[g for g in d["sheets"] if g["file"].startswith("story-") and g["times"][0]<=b and g["times"][-1]>=a]
            if ids:rule["image"]=max(ids,key=lambda g:min(b,g["times"][-1])-max(a,g["times"][0]))["file"]
    for field,kind,check in [("card","card",profiles.card),("beats","title",profiles.beats)]:
        if field in notes:
            k=notes[field]
            if entries[k]["kind"]!=kind:raise ValueError("重点模板类型不匹配")
            fit=profiles.read(folder/k/"fit.json")
            if fit["level"]!=3 or not (folder/k/"compare.mp4").is_file():raise ValueError("效果尚未通过技术检查")
            p[field]=check(fit["params"])
            p[field+"_source"]=k
    style_view.collection(folder,p,entries)
    save(folder/"profile.json",p)
    return p

def update_index(root):
    from style_scan import save
    found=[]
    for file in sorted(root.glob("*/profile.json")):
        if file.parent.name.startswith("."):continue
        p=profiles.read(file)
        if p.get("schema")=="cs2-style/1":
            found.append(dict(name=p["name"],file=file.relative_to(root).as_posix(),topics=sorted(
                {r["topic"] for r in p["rules"]} | ({"card"} if "card" in p else set()) | ({"title"} if "beats" in p else set()))))
    token=root/("."+uuid.uuid4().hex)
    save(token,found)
    token.replace(root/"styles.json")

def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("action",choices=["scan","detail","card","title","build","mix","list","feedback"])
    parser.add_argument("input",nargs="*",type=Path)
    parser.add_argument("--store",type=Path)
    parser.add_argument("--name",default="Study")
    parser.add_argument("--study",help="将深度分析放在该轮标准学习目录下")
    parser.add_argument("--start",type=float,default=0)
    parser.add_argument("--end",type=float)
    parser.add_argument("--id",default="PLAYER")
    parser.add_argument("--beats",nargs=3,type=float)
    parser.add_argument("--opponents",type=int)
    parser.add_argument("--topics",action="append")
    parser.add_argument("--scope",choices=["one","style","global"],default="one")
    parser.add_argument("--note")
    parser.add_argument("--approved",choices=("card","title"),help="仅用户明确认可该版本效果时使用")
    parser.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    args=parser.parse_args()
    store=store_path(args.store)
    if args.action=="list":
        print("默认",profiles.BASE,"\n个人库",store)
        if (store/"styles.json").exists():print((store/"styles.json").read_text(encoding="utf8"))
        if (store/"feedback.jsonl").exists():print("偏好记录",store/"feedback.jsonl")
        return
    if args.study:
        if args.action not in ("detail","card","title"):raise ValueError("仅重点效果支持 --study")
        store=child(store,args.study)
        if not store.is_dir() or (store/"profile.json").exists():raise ValueError("请指定尚未入库的标准学习项目")
    target=child(store,args.name)
    if args.action=="feedback":
        if not args.note or not args.note.strip() or (args.scope!="global" and args.name=="Study"):
            raise ValueError("单次或风格反馈必须写明项目或风格名称")
        store.mkdir(parents=True,exist_ok=True)
        record=dict(scope=args.scope,name=args.name,note=args.note,time=datetime.now().isoformat())
        if args.approved:
            profile=target/"profile.json"
            key="card" if args.approved=="card" else "beats"
            if args.scope!="style" or key not in profiles.read(profile):
                raise ValueError("仅能确认该风格已实现的效果")
            record.update(approved=args.approved,level=4,sha256=hashlib.sha256(profile.read_bytes()).hexdigest())
        with setup.checked(store/"feedback.jsonl").open("a",encoding="utf8") as out:
            out.write(json.dumps(record,ensure_ascii=False)+"\n")
        return
    if not args.input:raise ValueError("缺少本地输入")
    local=setup.owned(setup.ROOT)
    cfg=setup.settings(local)
    if not args.worker:
        exe=setup.python_for(local,cfg)
        return sp.call([exe,"-B","-I","-X","utf8",Path(__file__).resolve(),"--worker",*sys.argv[1:]])
    from style_scan import scan,save
    from style_view import item
    if args.action=="build":
        if len(args.input)!=1:raise ValueError("需指定单份观察记录")
        assemble(target,profiles.read(args.input[0]))
        update_index(store)
        print(target/"index.html")
        return
    if target.exists():raise ValueError("已有同名记录，请为新版本另取名")
    if args.action=="mix":
        if not args.topics or len(args.topics)!=len(args.input):raise ValueError("每个来源需要一个 --topics")
        profile=profiles.merge(args.name,[(profiles.read(f),t.split(",")) for f,t in zip(args.input,args.topics)])
        target.mkdir(parents=True)
        save(target/"profile.json",profile)
        update_index(store)
        print(target/"profile.json")
        return
    media,_,why=setup.probes.media(cfg,setup.ROOT)
    if not media:raise ValueError(why)
    target.mkdir(parents=True)
    print("学习目录",target,flush=True)
    if args.action=="scan":
        files=[]
        for f in args.input:
            if f.is_dir():files.extend(sorted(x for x in f.iterdir() if x.suffix.lower() in (".mp4",".mkv",".mov",".webm",".m4v",".avi")))
            else:files.append(f)
        if not files:raise ValueError("未找到参考片")
        for i,path in enumerate(files,1):
            dest=target/f"R{i:02d}"
            dest.mkdir()
            scan(media,path.resolve(),dest,args.start,args.end)
            item(dest)
            print(dest/"index.html")
        return
    if args.end is None or len(args.input)!=1:raise ValueError("深度学习需单个视频和明确的结束时间")
    import style_deep
    path=args.input[0].resolve()
    a,b=args.start,args.end
    if args.action=="card":style_deep.fit(media,path,a,b,target,args.id)
    elif args.action=="title":style_deep.title(media,path,a,b,target,args.beats,args.opponents)
    else:style_deep.window(media,path,a,b,"detail",target)
    item(target)
    if not args.study and (target/"profile.json").exists():update_index(store)
    print(target/"index.html")

if __name__=="__main__":
    try:sys.exit(main())
    except (ValueError,TypeError,KeyError,ImportError,AttributeError,IndexError,OSError,sp.SubprocessError,ArithmeticError) as err:
        sys.exit("学习未完成，已保留原文件。"+str(err))
