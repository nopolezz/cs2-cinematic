"""Windows project-local installer and read-only environment check."""
from __future__ import annotations
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import uuid

if __name__ == "__main__" and (sys.platform!="win32" or sys.version_info < (3,10) or sys.maxsize<2**32):
    sys.exit("需要 Windows 和 64 位 Python 3.10 以上版本，建议使用 3.12。")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0,str(HERE))
import probes
import portable

MARK = "cs2-cinematic-local/1"
PATHS = ("steam","cs2","hlae","ffmpeg_bin","parser_python")
FOLDERS = ("demos","exports","takes","cache","tools","envs")
GiB = 1024**3

def checked(path):
    try:
        attrs = path.lstat()
    except FileNotFoundError:
        return path
    if (getattr(attrs,"st_file_attributes",0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or stat.S_ISLNK(attrs.st_mode)):
        raise ValueError("工作区包含链接或联接点，为保护原目录已停止。")
    return path

def owned(root, create=False):
    local = checked(root/".local")
    marker = local/"owner.txt"
    if not local.exists():
        if not create:
            return local
        local.mkdir()
        with marker.open("x",encoding="ascii") as f:
            f.write(MARK)
    if not checked(marker).is_file() or marker.read_text(encoding="ascii") != MARK:
        raise ValueError(".local 已有其他内容或初始化不完整。请在全新文件夹解压，原目录已保留。")
    for name in (*FOLDERS, "paths.json","runtime.json","report.md","active.txt"):
        child = checked(local/name)
        if child.exists() and (child.is_dir() != (name in FOLDERS)):
            raise ValueError("初始化目录中有同名文件冲突，未覆盖。")
    if create:
        for name in FOLDERS:
            (local/name).mkdir(exist_ok=True)
    return local

def settings(local):
    path = local/"paths.json"
    if not path.exists():
        return {}
    cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(cfg,dict) or any(k not in PATHS or not isinstance(v,str) or
            not Path(v).is_absolute() or str(Path(v)).startswith("\\\\") for k,v in cfg.items()):
        raise ValueError("paths.json 只接受指定工具的本地绝对路径。")
    return cfg

def commit(file,text):
    checked(file)
    if file.is_file() and file.read_bytes()==text.encode():
        return
    tmp=file.with_name(file.name+"."+uuid.uuid4().hex+".tmp")
    with tmp.open("x",encoding="utf-8",newline="\n") as f:
        f.write(text)
    os.replace(tmp,file)

def python_for(local,cfg):
    active=local/"active.txt"
    if active.exists():
        token=active.read_text(encoding="ascii").strip()
        if not re.fullmatch("parser-[0-9a-f]{32}",token):
            raise ValueError("独立环境指针无效，未运行解析器。")
        folder=checked(local/"envs"/token)
        return checked(checked(folder/"Scripts")/"python.exe")
    return Path(cfg.get("parser_python",sys.executable))

def install_parser(local, wheel_dir=None):
    # Never update a pre-existing interpreter. Publish the pointer only after smoke tests.
    if sys.version_info[:2]!=(3,12):
        raise ValueError("本版固定依赖需要 Python 3.12，请使用 Install.cmd。")
    name="parser-"+uuid.uuid4().hex
    folder=checked(local/"envs")/name
    folder.mkdir()
    exe=folder/"Scripts/python.exe"
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(("PIP_","PYTHON"))}
    env["PIP_CONFIG_FILE"]=os.devnull
    temp=folder/"temp"
    temp.mkdir()
    env["TMP"]=env["TEMP"]=str(temp)
    subprocess.run([sys.executable,"-I","-B","-m","venv",folder],env=env,check=True,timeout=150)
    source = ["--no-index","--find-links",str(wheel_dir)] if wheel_dir else ["--index-url","https://pypi.org/simple"]
    requirements=["--require-hashes","-r",str(HERE/"parser-win312.lock")]
    subprocess.run([exe,"-I","-B","-m","pip","--isolated","--disable-pip-version-check",
                    "--no-cache-dir","install","--no-input","--only-binary=:all:","--no-compile",
                    *source,*requirements],check=True,env=env,timeout=600)
    subprocess.run([exe,"-I","-B","-m","pip","--isolated","--disable-pip-version-check","check"],
                   check=True,env=env,timeout=60)
    if not probes.parser_info(exe):
        raise ValueError("安装后的解析器未通过导入测试，未切换环境。")
    commit(local/"active.txt",name)

def estimate(seconds,fps):
    # Uncompressed planar YUV420p equivalent. Not a prediction of compressed file size.
    return math.ceil(seconds*fps*1920*1080*1.5)/GiB

def inspect(root,local,cfg,seconds,fps):
    loc=probes.locations(root,cfg)
    checks=[]
    def add(key,title,ok,info,optional=False):
        checks.append({"id":key,"name":title,"state":"pass" if ok else "warn" if optional else "missing",
                       "detail":info})
    add("python","Python",True,sys.version.split()[0]+" / 64 位")
    add("steam","Steam",loc["steam"],"已定位" if loc["steam"] else "请确认 Steam 已安装或指定 steam 路径")
    add("cs2","CS2",loc["cs2"],"找到游戏程序和 gameinfo.gi" if loc["cs2"] else "请确认 Steam 库或指定 cs2 游戏根目录")
    h=loc["hlae"]
    add("hlae","HLAE",h,("已找到 Source 2 组件 "+probes.version(h/"HLAE.exe")) if h else
        "需要 HLAE.exe 和 x64/AfxHookSource2.dll，请提供 HLAE 文件夹")
    ff,encoders,detail=probes.media(cfg,root)
    loc["ffmpeg_bin"]=ff
    add("media","FFmpeg / FFprobe",ff,detail)
    exe=python_for(local,cfg)
    parser=probes.parser_info(exe)
    loc["parser_python"]=exe if parser else None
    add("parser","Demo 解析",parser,("demoparser2 "+parser["demoparser2"]+" 和 NumPy "+parser["numpy"]+" 导入通过") if parser
        else "可指定已有 parser_python，或授权新建专用解析环境")
    devices=probes.gpu()
    add("gpu","OpenCL 显卡",devices,"、".join(devices) or
        "未检测到 OpenCL GPU，分镜精修需要可用的显卡驱动。--base 仅适用于无分镜剪辑。",True)
    csc=probes.compiler()
    add("compiler","C# 编译器",csc,"已找到 64 位编译器" if csc else
        "缺少 64 位 .NET Framework 4.x 的 csc.exe，精修和基础版均无法导出。",True)
    free=shutil.disk_usage(local if local.exists() else root).free/GiB
    raw=estimate(seconds,fps)
    add("space","可用空间",free>=raw,
        f"{free:.1f} GiB。{seconds} 秒、{fps} FPS、1080p 单路未压缩画面约 {raw:.1f} GiB，未含缓存和多机位",True)
    pending=checked(checked(local/"guard")/"pending.json").exists()
    if pending:
        add("pending","配置保护",False,"发现未完成的录制会话，请运行 Guard.cmd 检查，在核对前不要开始录制。")
    elif loc["steam"] and loc["cs2"]:
        add("profile","CS2 本地配置",*probes.cs2_profile(loc["steam"]),optional=True)
    report={"schema":1,"checks":checks,"encoder_list":encoders,"paths":{k:str(v) for k,v in loc.items() if v},
            "ready":all(c["state"]!="missing" for c in checks),"input_seconds":seconds,"input_fps":fps}
    return report

def describe(report):
    status={"pass":"通过","warn":"注意","missing":"缺少"}
    title="基础检查通过" if report["ready"] else "基础环境待补齐"
    lines=["# CS2 Cinematic · "+title,""]
    for c in report["checks"]:
        lines.append("- 【{}】{}　{}".format(status[c["state"]],c["name"],c["detail"]))
    if report["encoder_list"]:
        lines.extend(["","FFmpeg 列出的编码器有 "+"、".join(report["encoder_list"])+"。本次只实测 libx264。"])
    lines.extend(["","未启动游戏或 HLAE，未改动游戏、Steam 和系统设置。仅检测组件，未验证真实录制或显卡渲染。"])
    if report["ready"] and any(c["id"] in ("profile","gpu","compiler") and c["state"]=="warn"
                               for c in report["checks"]):
        lines.extend(["","可先索引 Demo 和离线预演。请在录制或导出前核对上面的注意项。"])
    elif report["ready"]:
        lines.extend(["","可双击 Guard.cmd 演练恢复。若剪辑组件就绪且素材已录齐，可将 plan.json 拖到 Edit.cmd。"])
    elif any(c["state"]=="missing" and c["id"] in ("hlae","media","parser") for c in report["checks"]):
        lines.extend(["","双击 Install.cmd 并确认后可补齐工具。如果已安装，请优先核对本机路径。"])
    return "\n".join(lines)+"\n"

def main(argv=None):
    if (HERE.parent.name!="cs2-cinematic" or HERE.parents[1].name!="skills"
            or HERE.parents[2].name!=".agents" or not (ROOT/"Start.cmd").is_file()):
        print("请在完整项目中运行，避免把工作区创建到其他目录。",file=sys.stderr)
        return 1
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("doctor","init","install-parser","install"),nargs="?",default="doctor")
    p.add_argument("--offline",action="store_true",help="只用 packages 中的安装包和 wheels")
    p.add_argument("--json",action="store_true",help="只输出无本地路径的 JSON 摘要")
    p.add_argument("--seconds",type=int,default=30)
    p.add_argument("--fps",type=int,default=480,choices=(120,240,480))
    p.add_argument("--wheels",type=Path)
    args=p.parse_args(argv)
    if not 1<=args.seconds<=86400:
        p.error("seconds 必须在 1 到 86400 之间")
    if args.wheels and (args.mode!="install-parser" or not args.wheels.is_dir()
            or args.wheels.resolve().drive.startswith("\\\\")):
        p.error("--wheels 只能用于 install-parser，并需指定本地 wheel 目录")
    if args.offline and args.mode!="install":
        p.error("仅 install 支持 --offline")
    if args.mode.startswith("install") and args.json:
        p.error("安装时需显示依赖安装输出")
    try:
        local=owned(ROOT,args.mode!="doctor")
        cfg=settings(local)
        if args.mode.startswith("install") and checked(checked(local/"guard")/"pending.json").exists():
            raise ValueError("有未完成的录制会话，请先运行 Guard.cmd 检查。")
        issues=[]
        if args.mode.startswith("install"):
            packages=checked(ROOT/"packages")
            needs_parser=not probes.parser_info(python_for(local,cfg))
            if needs_parser and sys.version_info[:2]!=(3,12):
                print("本版解析依赖需要独立 Python 3.12。")
                return 4
            if args.mode=="install":
                missing=[]
                if not probes.locations(ROOT,cfg)["hlae"]:
                    missing.append(("hlae","hlae",local/"tools/HLAE"))
                if not probes.media(cfg,ROOT)[0]:
                    missing.append(("media","ffmpeg_bin",local/"tools/ffmpeg/bin"))
                for key,setting,managed in missing:
                    if setting in cfg and Path(cfg[setting])!=managed:
                        issues.append(setting+" 指定的路径无效，请先修正 paths.json。")
                        continue
                    try:
                        portable.install(key,local,packages,args.offline)
                    except (OSError, ValueError,subprocess.SubprocessError) as err:
                        issues.append(key+" 安装未完成。"+str(err))
            if needs_parser:
                wheels=checked(packages/"wheels") if args.offline else args.wheels
                if wheels and not wheels.is_dir():
                    issues.append("缺少离线依赖目录 packages/wheels。")
                else:
                    try:
                        install_parser(local,wheels)
                    except (OSError, ValueError,subprocess.SubprocessError) as err:
                        issues.append("解析器安装未完成，请检查网络或完整的离线包。"+type(err).__name__)
        report=inspect(ROOT,local,cfg,args.seconds,args.fps)
        summary=describe(report)
        if issues:
            summary+="\n"+"\n".join(issues)+"\n"
        if args.mode!="doctor":
            commit(local/"runtime.json",json.dumps(report,indent=2,ensure_ascii=False)+"\n")
            commit(local/"report.md",summary)
        if args.json:
            print(json.dumps({k:v for k,v in report.items() if k!="paths"},ensure_ascii=False))
        else:
            print(summary)
        return 1 if issues else (0 if report["ready"] else 2)
    except (OSError,ValueError,subprocess.SubprocessError) as err:
        print("初始化未完成。"+(str(err) if isinstance(err,ValueError) else
              type(err).__name__+"，请检查目录权限、安装来源和可用空间。已有环境未被替换。"),file=sys.stderr)
        return 1
if __name__=="__main__":
    sys.exit(main())
