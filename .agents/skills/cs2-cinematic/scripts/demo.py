"""Offline parser launcher. Does not import a capture or game adapter."""
from __future__ import annotations
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
if __name__=="__main__":
    sys.path.insert(0,str(HERE))
import setup_env as setup
import demo_source
from demo_index import clean,inspect_demo,need
from capture_plan import build
from plan_view import index_page,plan_page

def arguments(argv):
    p=argparse.ArgumentParser(description="CS2 离线回合索引与录制计划")
    p.add_argument("demo",nargs="?",type=Path)
    p.add_argument("--player")
    p.add_argument("--round",type=int)
    p.add_argument("--freeze-tick",type=int)
    p.add_argument("--card")
    p.add_argument("--at",help="提示时间，不裁掉其他事件")
    p.add_argument("--start",help="仅选此时间前后 10 秒，或搭配 --end 选择区间")
    p.add_argument("--end")
    p.add_argument("--replay",nargs=2,type=int,metavar=("FIRST","LAST"),
                   help="按所选时段内的击杀序号生成连续第一人称和高位回看候选，从 1 开始，至少两杀")
    p.add_argument("--flight-after",type=int,metavar="K",
                   help="在第 K 杀到下一次交火之间生成离身、跟随和归位候选，从 1 开始")
    p.add_argument("--mode",choices=["elapsed","left","plant","demo"],default="elapsed")
    p.add_argument("--interactive",action="store_true")
    p.add_argument("--json-only",action="store_true",help="工程内部使用，仅保存索引与计划数据")
    p.add_argument("--worker",action="store_true",help=argparse.SUPPRESS)
    args=p.parse_args(argv)
    if not args.interactive and (any([args.player is not None,args.round is not None,args.at,args.start,
                                     args.end,args.card,args.freeze_tick is not None,
                                     args.replay is not None,args.flight_after is not None]) and
                                 not (args.player and args.round)):
        p.error("生成计划需同时给出 --player 和 --round。")
    return args

def save(local,meta,plan,*,json_only=False):
    root=setup.checked(local/"plans")
    root.mkdir(exist_ok=True)
    stem=datetime.now().strftime("%Y%m%d-%H%M%S-%f")+"-"+meta["sha256"][:8]
    if plan:
        stem+=f'-R{plan["round"]:02}'
    target=root/stem
    with tempfile.TemporaryDirectory(dir=root) as temp:
        stage=Path(temp)/"result"
        stage.mkdir()
        for name,obj in [("index",meta),("plan",plan)]:
            if obj is not None:
                if not json_only:
                    page=plan_page(meta,obj) if name=="plan" else index_page(meta)
                    (stage/(name+".html")).write_text(page,encoding="utf8")
                (stage/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")
        stage.rename(target)
    return target

def run_one(path,args,local):
    print("正在离线读取",clean(path.name),flush=True)
    stat=path.stat()
    parser,meta=inspect_demo(path)
    print(f'{meta["map"]}　{len(meta["rounds"])} 个完整回合　{len(meta["roster"])} 位选手')
    query=args.player
    number=args.round
    card=args.card
    if args.interactive and not (query and number):
        print("可选回合　"+" ".join(str(r["round"]) for r in meta["rounds"]))
        for i,who in enumerate(meta["roster"],1):
            print(f'{i:2}. {who["name"]}')
        name=input("输入选手序号，直接回车仅生成索引 > ").strip()
        if name:
            need(name.isdigit() and 1<=int(name)<=len(meta["roster"]),"选手序号不在列表中。")
            query=meta["roster"][int(name)-1]["id"]
            number=int(input("第几回合 > ").strip())
            card=input("卡面 ID，默认使用选手昵称 > ").strip()
    if args.replay is not None or args.flight_after is not None:
        need(query and number is not None,"选用回放或穿梭需要指定选手和回合。")
    plan=None
    if query and number is not None:
        plan=build(parser,meta,number,query,freeze=args.freeze_tick,card=card,at=args.at,
                   start=args.start,end=args.end,mode=args.mode,replay=args.replay,flight_after=args.flight_after)
    after=path.stat()
    need((after.st_size,after.st_mtime_ns)==(stat.st_size,stat.st_mtime_ns),"Demo 在解析期间发生变化，未保存计划。")
    demo_source.remember(local,meta["sha256"],path)
    json_only=getattr(args,"json_only",False)
    dest=save(local,meta,plan,json_only=json_only)
    ext=".json" if json_only else ".html"
    if plan:
        print(f'{plan["player"]["name"]}　第 {number} 回合　{len(plan["kills"])} 杀　'
              f'{len(plan["shots"])} 个镜头　{len(plan["takes"])} 条素材需求')
        print("计划",dest/("plan"+ext))
    else:
        print("索引",dest/("index"+ext))
    print("仅生成本地文件，未启动游戏、HLAE 或录制。")

def main(argv):
    args=arguments(argv)
    need((setup.ROOT/"Start.cmd").is_file(),"请保留完整项目目录。")
    local=setup.owned(setup.ROOT,True)
    if not args.worker:
        exe=setup.python_for(local,setup.settings(local))
        need(exe.is_file(),"找不到配置的解析环境，请检查 paths.json。")
        # Keep the native parser in a dedicated process. The file path is never a shell command.
        result=subprocess.run([exe,"-I","-B","-X","utf8",Path(__file__).resolve(),"--worker",*argv])
        if result.returncode not in (0,1,2):
            print("解析进程异常退出，请检查文件完整性及解析器版本。",file=sys.stderr)
        return result.returncode
    dragged=os.environ.get("CS2_DEMO_INPUT") if args.interactive else None
    if dragged and not args.demo:
        args.demo=Path(dragged)
    choices=[args.demo.resolve()] if args.demo else sorted((local/"demos").glob("*.dem"))
    need(choices,"请把已解压的 .dem 放入 .local/demos，或指定文件路径。")
    if len(choices)>1 and args.interactive:
        for i,item in enumerate(choices,1):
            print(f"{i}. {clean(item.name)}")
        n=int(input("选择 Demo 序号 > "))
        need(1<=n<=len(choices),"Demo 序号超出范围。")
        choices=[choices[n-1]]
    need(not args.player or len(choices)==1,"生成计划请指定一份 Demo。")
    failed=False
    for path in choices:
        try:
            run_one(path,args,local)
        except ImportError:
            print("未找到完整解析依赖，请用 Install.cmd 检查。",file=sys.stderr)
            return 2
        except Exception as exc:
            print(f"{clean(path.name)} 解析失败　{clean(exc) or type(exc).__name__}",file=sys.stderr)
            failed=True
    return 1 if failed else 0

if __name__=="__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError,OSError) as e:
        print("未完成　"+clean(e),file=sys.stderr)
        sys.exit(1)
