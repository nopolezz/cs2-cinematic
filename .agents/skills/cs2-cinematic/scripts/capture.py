"""One planned offline CS2 shot per invocation. No launch without --record."""
from __future__ import annotations
import argparse
import configparser
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import config_guard as guard
from config_guard import require
import setup_env as setup
import probes
from startup_window import StartupWindow


def fingerprint(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1048576),b""):
            h.update(block)
    return h.hexdigest()


def release_demo_copy(local, folder, original, initial_stat, report):
    """Only discard the private playback copy after a successful, verified take."""
    config = report.get("config", {})
    if (not report.get("source") or not report.get("preview")
            or config.get("pending") is not False
            or not all(config.get(k) is True for k in ("exact", "restored", "launch_match"))):
        return False
    if folder.parent != local/"takes" or not re.fullmatch(r"[ST][0-9]{2,4}-CINE[0-9a-f]{12}", folder.name):
        return False
    try:
        original = original.absolute()
        def source_stat():
            for parent in original.parents:
                setup.checked(parent)
            return setup.checked(original).lstat()
        source = source_stat()
        demo = guard.plain(local, "takes", folder.name, "match.dem")
        def unchanged():
            current = guard.plain(local, "takes", folder.name, "match.dem").lstat()
            now = source_stat()
            return (not guard.plain(local, "guard", guard.PENDING).exists()
                    and os.path.samestat(source, now) and now.st_size == source.st_size
                    and now.st_mtime_ns == source.st_mtime_ns
                    and os.path.samestat(initial_stat, current) and current.st_nlink == 1
                    and current.st_size == initial_stat.st_size
                    and current.st_mtime_ns == initial_stat.st_mtime_ns)
        if (not original.is_file() or not demo.is_file() or not unchanged() or original.samefile(demo)
                or fingerprint(original) != report["sha256"]
                or fingerprint(demo) != report["sha256"] or not unchanged()):
            return False
        demo.unlink()
        return True
    except (OSError, ValueError, KeyError):
        return False


def number(x,lo,hi):
    require(type(x) in (float,int) and lo<=x<=hi and math.isfinite(x),"镜头参数越界。")
    return x


def tick(x):
    require(type(x) is int,"时间点必须是整数 Tick。")
    return number(x,0,10000000)


def camera(keys,fov,begin,end):
    require(isinstance(keys,list) and 2<=len(keys)<=256,"缺少机位或关键帧数量异常。")
    checked=[]
    for k in keys:
        t=tick(k["tick"])
        require(begin<=t<end and (not checked or t>checked[-1]["tick"]),"关键帧时间无序或超出镜头。")
        row={"tick":t,"roll":number(k.get("roll",0),-180,180),"fov":number(k.get("fov",fov),5,150)}
        for field in ("xyz","look_at"):
            pts=k[field]
            require(isinstance(pts,list) and len(pts)==3,"机位坐标需有三轴。")
            row[field]=[number(x,-65536,65536) for x in pts]
        require(math.dist(row["xyz"],row["look_at"])>=1,"机位与注视点重合。")
        checked.append(row)
    return checked


def job(plan,selection,override=None):
    require(plan["schema"]=="cs2-capture-plan/1" and plan["capture"]["size"]==[1920,1080]
            and plan["tick_rate"]==64,"需要 64 Tick、1080p 的录制计划。")
    require(re.fullmatch(r"[ST][0-9]{2,4}",selection),"指定一个镜头 S 编号或素材 T 编号。")
    def find(rows,key):
        hits=[v for v in rows if v["id"]==key]
        require(len(hits)==1,"找不到唯一条目 "+key)
        return hits[0]
    if selection.startswith("S"):
        shot=find(plan["shots"],selection)
        take=find(plan["takes"],shot["source"])
        begin,end=tick(shot["in_tick"]),tick(shot["out_tick"])+1
    else:
        take=find(plan["takes"],selection)
        shot=find(plan["shots"],take["shots"][0])
        begin,end=tick(take["start_tick"]),tick(take["end_tick"])+1
    require(shot["id"] in take["shots"] and shot["source"]==take["id"]
            and shot["kind"]==take["kind"] and shot["fps"]==take["fps"] in (240,480)
            and type(take["fps"]) is int,"素材与镜头不匹配。")
    require(380<=begin<end and 8<=end-begin<=64*60 and
            tick(take["start_tick"])<=begin<end<=tick(take["end_tick"])+1,
            "区间超出素材范围、太短、超过 60 秒或缺少预热时间。")
    name=plan["player"]["name"]
    require(isinstance(name,str) and 0<len(name.strip())<=128,"缺少观战选手。")
    if shot["kind"]=="pov":
        require(override is None and shot["target"]==take["target"]==plan["player"]["id"],
                "第一人称必须锁定主选手，不支持机位覆盖。")
        keys=[]
    else:
        require(len(take["shots"])==1,"自由机位只支持单镜头。")
        cam=shot["camera"]
        if override is not None:
            require(override["sha256"]==plan["sha256"] and override["shot"]==shot["id"],
                    "外部机位与比赛或镜头不匹配。")
            cam=override
        keys=camera(cam["keys"],cam.get("fov_hint"),begin,end)
    seek=begin-300
    # A defuse bar already present at seek can survive a spectator change.
    # Some demos only report completion. Pre-roll before the longest possible
    # defuse in that case, without changing the captured interval or camera.
    objectives=plan.get("objectives",[])
    starts=[tick(e["tick"]) for e in objectives if e.get("kind")=="bomb_begindefuse"]
    for e in objectives:
        if e.get("kind")=="bomb_defused":
            done=tick(e["tick"])
            if begin<=done and done-640<end and not any(done-640<=s<done for s in starts):
                starts.append(done-640)
    for start in starts:
        if begin-768<=start<end:
            seek=min(seek,max(80,start-240))
    data=dict(name=name.strip().lower(),rate=64,fps=take["fps"],begin=begin,end=end,
              seek=seek,keys=keys)
    pid=plan["player"].get("id","")
    if isinstance(pid,str) and re.fullmatch("[0-9]{17}",pid):
        data["steam"]=pid
        data["names"]=list(dict.fromkeys(" ".join(n.split()).lower() for n in
                           [name,*plan["player"].get("aliases",[])] if isinstance(n,str) and n.strip()))
    alias=plan.get("card","").strip().lower()
    if len(alias)>=2 and data["name"].endswith(" "+alias):
        data["alternate"]=alias
    return data


def game_path(path):
    value=path.as_posix()
    require(re.fullmatch(r"[A-Za-z]:/[a-zA-Z0-9_./ -]+",value) and ".." not in path.parts,
            "请将项目解压到英文、数字、空格、点、短横线或下划线组成的本地路径。原 Demo 可用中文路径。")
    return value


def script(data,session,out,tag):
    cfg=dict(data,enter=session["enter"],leave=session["leave"],out=game_path(out),tag=tag)
    template=(HERE/"record.js").read_text(encoding="utf8")
    return template.replace("/*JOB*/null",json.dumps(cfg,ensure_ascii=True,allow_nan=False))


def check_encoder(hlae,media,local,record):
    folder=guard.plain(hlae,"ffmpeg")
    ini=guard.plain(folder,"ffmpeg.ini")
    exe=media/"ffmpeg.exe"
    if ini.exists():
        cfg=configparser.ConfigParser(interpolation=None)
        cfg.read(ini,encoding="utf-8-sig")
        require(exe.samefile(Path(cfg["Ffmpeg"]["Path"])),"HLAE 指向其他 FFmpeg，请核对本机工具路径。")
    elif (folder/"bin/ffmpeg.exe").exists():
        require(exe.samefile(folder/"bin/ffmpeg.exe"),"HLAE 内置 FFmpeg 与已检查的版本不同。")
    else:
        require(hlae==local/"tools/HLAE" and str(exe).isascii(),
                "已有 HLAE 未配置 FFmpeg，请检查 ffmpeg/ffmpeg.ini。")
        if record:
            folder.mkdir(exist_ok=True)
            guard.durable_new(ini,("[Ffmpeg]\r\nPath="+str(exe)+"\r\n").encode("ascii"))


def launch(paths,folder,session):
    hlae=paths["hlae"]
    def quoted(path):
        s=game_path(path)
        return '"'+s+'"' if ' ' in s else s
    flags=" ".join(session["launch_args"]).replace("-windowed","-sw")
    # Local offline capture only. Leave the user's Steam launch options untouched.
    options=("-steam -insecure "+flags+" -afxDisableSteamStorage -condebug +sv_lan 1 "+
             "+mirv_script_load "+quoted(folder/"run.js")+" +playdemo "+quoted(folder/"match.dem"))
    guard.game_closed()
    game=paths["cs2"]/"game/bin/win64/cs2.exe"
    window=StartupWindow(game)
    loader=subprocess.Popen([hlae/"HLAE.exe","-customLoader","-autoStart","-noGui",
        "-programPath",game,
        "-hookDllPath",hlae/"x64/AfxHookSource2.dll","-cmdLine",options],
        cwd=hlae,env={**os.environ,"SteamAppId":"730"})
    started=time.monotonic()
    while not guard.game_running():
        require(time.monotonic()-started<90,"未检测到 CS2 启动，请检查 HLAE。")
        time.sleep(.3)
    print("CS2 已启动，等待离线回放结束。",flush=True)
    while guard.game_running():
        elapsed=time.monotonic()-started
        require(elapsed<900,"等待超时，请退出本次 CS2 后检查待恢复会话。")
        window.poll(elapsed)
        time.sleep(.1 if window.status=="waiting" else .6)
    loader.wait(timeout=20)
    time.sleep(3)
    guard.game_closed()
    return window.summary()


def trace(log,tag,data):
    events=re.findall(re.escape(tag)+r" ([A-Z]+(?: [0-9]+)*)",log)
    kinds=[s.split()[0] for s in events]
    expected=["LOADED","SEEK"]+(["CAM","VIEW"] if data["keys"] else ["POV"])+["START","STOP","EXIT"]
    require(kinds==expected,"未确认完整采集流程，日志标签为 "+str(events))
    start,stop=[int(x.split()[1]) for x in events[-3:-1]]
    require(0<=start-data["begin"]<=4 and 0<=stop-data["end"]<=4,"实际时间超出允许误差。")
    if data["keys"]:
        require(abs(int(events[-2].split()[2])-(stop-start)*data["fps"]/64)<15,"自由机位采样数异常。")
    return events


def run(args):
    return subprocess.run(args,check=True,stdout=subprocess.PIPE,timeout=300).stdout


def tail_jump(raw):
    """Check for an abrupt return to the default spectator camera on the last frame."""
    frame=32*18
    if len(raw)<frame*7:
        return False
    def diff(i):
        return sum(abs(x-y) for x,y in zip(raw[i-frame:i],raw[i:i+frame]))/frame
    changes=[diff(i) for i in range(len(raw)-6*frame,len(raw),frame)]
    return changes[-1]>max(20,5*max(changes[:-1]))


def panel_present(frame):
    """Flag the rectangular green defuse UI in 320 x 180 RGB, not a green reticle."""
    def ratio(y):
        start=(y*320+118)*3
        strip=frame[start:start+84*3]
        return sum(g>65 and g>1.25*r and g>1.3*b for r,g,b in
                   zip(strip[::3],strip[1::3],strip[2::3]))/84
    return sum(ratio(y)>.7 for y in range(106,126,2))>=7 and ratio(100)<.45 and ratio(129)<.45


def check_panel(ff,preview):
    raw=run([ff,"-v","error","-i",preview,"-an","-vf",
             "select='not(mod(n,12))',scale=320:180:flags=area,format=rgb24","-vsync","0","-f","rawvideo","-"])
    n=320*180*3
    require(raw and len(raw)%n==0,"无法检查进度条。")
    return sum(panel_present(raw[i:i+n]) for i in range(0,len(raw),n))


def inspect(media,file,fps,seconds):
    info=json.loads(run([media/"ffprobe.exe","-v","error","-show_streams","-of","json",file]))
    v=next(s for s in info["streams"] if s["codec_type"]=="video")
    require((v["width"],v["height"])==(1920,1080) and Fraction(v["avg_frame_rate"])==fps,
            "帧率或分辨率不匹配。")
    raw=run([media/"ffmpeg.exe","-v","error","-xerror","-i",file,"-an",
             "-vf","scale=32:18:flags=area,format=gray","-vsync","0","-f","rawvideo","-"])
    n=len(raw)//576
    require(len(raw)==576*n and n>1 and abs(n/fps-seconds)<=.1,"解码时长不符。")
    first=raw[:576]
    require(max(raw)>40 and any(sum(abs(a-b) for a,b in zip(first,raw[i:i+576]))>576
            for i in range(576,len(raw),576)),"可能黑屏或静帧，请检查素材。")
    return {"frames":n,"fps":fps,"size":[1920,1080],"duration":round(n/fps,5),
            "tail_jump":tail_jump(raw)}


def verify(media,folder,data):
    video=folder/"video.mp4"
    audio=folder/"audio.wav"
    ff=media/"ffmpeg.exe"
    fps=data["fps"]
    raw=inspect(media,video,fps,(data["end"]-data["begin"])/64)
    pcm=run([ff,"-v","error","-xerror","-i",audio,"-ac","1","-ar","16000","-f","s16le","-"])
    require(abs(len(pcm)/32000-raw["duration"])<.15 and any(pcm),"原声为空或音画长度不匹配。")
    preview=folder.parents[1]/"preview.mp4"
    step=fps//120
    # Approximate a 270 degree shutter over one 120 Hz interval.
    mix="tmix=frames=3" if step==4 else "tmix=frames=2:weights='2 1'"
    usable=raw["frames"]-int(raw["tail_jump"] and bool(data.get("keys")))
    repair=("trim=end_frame=%d,tpad=stop=1:stop_mode=clone,"%usable if usable<raw["frames"] else "")
    vf=repair+mix+",select='eq(mod(n,%d),%d)',setpts=N/(120*TB)"%(step,step-1)
    run([ff,"-v","error","-n","-i",video,"-i",audio,"-vf",vf,"-r","120","-c:v","libx264",
        "-preset","fast","-crf","15","-pix_fmt","yuv420p","-c:a","aac","-b:a","256k",
        "-movflags","+faststart",preview])
    proxy=inspect(media,preview,120,raw["duration"])
    require(abs(proxy["frames"]-raw["frames"]//step)<=1,"预览抽帧数异常。")
    require(not proxy["tail_jump"],"预览尾帧跳变，请人工检查。")
    if data.get("keys"):
        require(not check_panel(ff,preview),"第三人称出现疑似拆包进度条，保留素材并停止后续录制。")
    return dict(source=raw,preview=proxy,audio_seconds=len(pcm)/32000,
                usable_source_frames=usable,preview_shutter_approx=270)


def capture(args,*,override=None,expected=None,account=None):
    def read(p):
        return json.loads(p.read_text(encoding="utf-8-sig"))
    plan=read(args.plan)
    data=job(plan,args.shot,read(args.camera) if args.camera else override)
    if expected is not None:
        require((plan["sha256"],data)==expected,"执行前计划发生变化，请重新预检。")
    require(args.demo.suffix.lower()==".dem" and fingerprint(args.demo)==plan["sha256"],
            "原 Demo 指纹与计划不匹配。")
    local=setup.owned(setup.ROOT)
    require((local/"takes").is_dir(),"请先通过 Start.cmd 初始化。")
    cfg=setup.settings(local)
    paths=probes.locations(setup.ROOT,cfg)
    require(all(paths.values()),"请检查 Steam、CS2、HLAE 的位置。")
    media,_,message=probes.media(cfg,setup.ROOT)
    require(media,message)
    profile=guard.Guard(paths["steam"],local,account)
    guard.game_closed()
    require(not profile.pending.exists(),"有待恢复的配置，请先预览。")
    try:
        status=profile.status()
    except (FileNotFoundError,ValueError):
        found,hint=probes.cs2_profile(paths["steam"])
        if not found:
            raise ValueError(hint) from None
        raise
    require(not status["pending"],"有待恢复的配置，请先预览。")
    tag="CINE"+uuid.uuid4().hex[:12]
    folder=local/"takes"/(args.shot+"-"+tag)
    game_path(folder)
    seconds=(data["end"]-data["begin"])/64
    require(shutil.disk_usage(local).free>args.demo.stat().st_size+setup.GiB+seconds*data["fps"]*3110400,
            "请按未压缩素材估算值预留空间。")
    check_encoder(paths["hlae"],media,local,False)
    print(args.shot,"第三人称" if data["keys"] else "第一人称",data["begin"],"到",data["end"]-1,
          "帧率",data["fps"],"时长",seconds,"秒",flush=True)
    if not args.record:
        print("离线预检通过，未启动游戏。")
        return
    require(guard.active_user(),"请在本机登录 Steam 后再录制。")
    folder.mkdir()
    print("工作目录",folder,flush=True)
    demo=folder/"match.dem"
    shutil.copyfile(args.demo,demo)
    copy_stat=demo.lstat()
    require(fingerprint(demo)==plan["sha256"],"Demo 副本校验未通过。")
    log=guard.plain(paths["cs2"],"game","csgo","console.log")
    if log.exists():
        guard.durable_new(folder/"console-before.log",guard.read_plain(log))
    check_encoder(paths["hlae"],media,local,True)
    with profile.recording() as session:
        print("备份已校验",session["session"],flush=True)
        content=script(data,session,folder/"raw",tag)
        guard.durable_new(folder/"run.js",content.encode("ascii"))
        require(guard.active_user() and (not account or account==str(guard.active_user())),
                "Steam 已退出或账号发生变化。")
        window=launch(paths,folder,session)
    print("退出后配置核对",session["result"],flush=True)
    print("启动窗口处理",window["status"],"尝试次数",window["attempts"],flush=True)
    events=trace(log.read_text(encoding="utf8",errors="replace"),tag,data)
    report=dict(selection=args.shot,sha256=plan["sha256"],job=data,events=events,
                playback_requested={"cl_demo_predict":0},
                override=bool(args.camera),config=session["result"],window=window)
    setup.commit(folder/"capture.json",json.dumps(report,ensure_ascii=False,indent=2))
    report.update(verify(media,folder/"raw/take0000",data))
    setup.commit(folder/"capture.json",json.dumps(report,ensure_ascii=False,indent=2))
    if not release_demo_copy(local,folder,args.demo,copy_stat,report):
        print("本次临时 Demo 未通过回收检查，保留到项目归档时复核。",flush=True)
    print(report["source"],report["preview"],folder/"preview.mp4",flush=True)
    return folder


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("plan",type=Path)
    parser.add_argument("demo",type=Path)
    parser.add_argument("--shot",required=True,help="一个 S 镜头或 T 素材编号")
    parser.add_argument("--camera",type=Path,help="仅接受对应 Demo 与镜头的机位 JSON")
    parser.add_argument("--record",action="store_true",help="仅在用户授权后，离线实录这一条并退出")
    try:
        capture(parser.parse_args())
    except (OSError,ValueError,KeyError,IndexError,TypeError,StopIteration,AttributeError,
            subprocess.SubprocessError,configparser.Error) as error:
        print("采集未通过，请检查原始输出及配置保护状态。",error,file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
