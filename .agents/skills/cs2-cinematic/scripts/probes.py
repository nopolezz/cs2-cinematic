"""Read-only Windows probes. No game, Steam, HLAE or driver utility is launched."""
from __future__ import annotations
import ctypes as ct
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import winreg

def run(args, data=b"", timeout=20):
    env = os.environ.copy()
    for name in ("FFREPORT", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP"):
        env.pop(name, None)
    p = subprocess.run([str(x) for x in args], input=data, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=timeout, check=True,
                       env=env, creationflags=subprocess.CREATE_NO_WINDOW)
    return p.stdout

def drives():
    bits = ct.windll.kernel32.GetLogicalDrives()
    for i in range(26):
        if bits & (1 << i):
            base = Path(chr(65+i) + ":/")
            if ct.windll.kernel32.GetDriveTypeW(str(base)) == 3:
                yield base

def registered_steam():
    for key, sub, field in (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ):
        try:
            with winreg.OpenKey(key, sub) as h:
                yield Path(winreg.QueryValueEx(h, field)[0])
        except OSError:
            pass

def first(roots, *files):
    for folder in roots:
        if all((folder / name).is_file() for name in files):
            return folder.resolve()
    return None

def locations(root, cfg, disks=None):
    disks = list(drives()) if disks is None else disks
    steam = first([Path(cfg["steam"])] if cfg.get("steam") else [
        *registered_steam(), *(d / name for d in disks for name in
                              ("Steam", "Program Files (x86)/Steam", "Program Files/Steam"))], "steam.exe")
    libraries = []
    if steam:
        libraries.append(steam)
        for vdf in ("steamapps/libraryfolders.vdf", "config/libraryfolders.vdf"):
            try:
                text = (steam/vdf).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for s in re.findall(r'"path"\s*"([^"]+)"', text, re.I):
                p = Path(s.replace("\\\\", "\\"))
                if p.is_absolute() and not str(p).startswith("\\\\"):
                    libraries.append(p)
    libraries.extend(d / "SteamLibrary" for d in disks)
    games = [p/"steamapps/common/Counter-Strike Global Offensive" for p in libraries]
    cs2 = first([Path(cfg["cs2"])] if cfg.get("cs2") else games, "game/bin/win64/cs2.exe",
                "game/csgo/gameinfo.gi")
    hlae_dirs = [root/".local/tools/HLAE", root/"HLAE", root.parent/"HLAE",
                 Path.home()/"Downloads/HLAE", Path.home()/"Desktop/HLAE"]
    hlae_dirs.extend(d / k for d in disks for k in ("HLAE", "Program Files/HLAE", "Program Files (x86)/HLAE"))
    hlae = first([Path(cfg["hlae"])] if cfg.get("hlae") else hlae_dirs,
                 "HLAE.exe", "x64/AfxHookSource2.dll")
    return {"steam": steam, "cs2": cs2, "hlae": hlae}

def cs2_profile(steam):
    """Check file presence only. Never read account settings or return identifiers."""
    import config_guard as guard
    try:
        active=guard.active_user()
        if active:
            users=[str(active)]
        else:
            users=guard.profiles(steam) if guard.plain(steam,"userdata").is_dir() else []
            if len(users)>1:
                return False,"有多个本地配置，请登录录制用的 Steam 账号后复检。"
        if users:
            home=guard.plain(steam,"userdata",users[0])
            cfg=guard.plain(home,"730","local","cfg")
            if (all(guard.plain(cfg,name).is_file() for name in guard.FILES)
                    and guard.plain(home,"config","localconfig.vdf").is_file()):
                return True,"已找到配置文件，录制前仍需核对账号和配置内容。"
    except (ValueError,OSError):
        return False,"无法确认 CS2 本地配置，请检查 Steam 目录权限和链接。"
    return False,("未找到完整配置。首次录制前请登录目标 Steam 账号，正常启动 CS2 并退出一次，"
                  "再运行 Start.cmd --check。索引和离线预演仍可用。")

def compiler():
    return (Path(os.environ["SystemRoot"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe").is_file()

def version(file):
    api = ct.WinDLL("version", winmode=0x800)
    size = api.GetFileVersionInfoSizeW(str(file), None)
    if size <= 0 or size > 16000000:
        return ""
    buf = ct.create_string_buffer(size)
    p = ct.POINTER(ct.c_uint32)()
    n = ct.c_uint()
    if api.GetFileVersionInfoW(str(file), 0, size, buf) and api.VerQueryValueW(
            buf, "\\", ct.byref(p), ct.byref(n)) and n.value >= 16:
        return ".".join(map(str, [p[2] >> 16, p[2] & 65535, p[3] >> 16, p[3] & 65535]))
    return ""

def media_candidates(cfg, root):
    if cfg.get("ffmpeg_bin"):
        yield Path(cfg["ffmpeg_bin"])
        return
    yield root/".local/tools/ffmpeg/bin"
    for folder in os.get_exec_path():
        path = Path(folder.strip('"'))
        if path.is_absolute() and path != Path.cwd() and not str(path).startswith("\\\\"):
            yield path
    for disk in drives():
        for folder in ("Shotcut", "ffmpeg/bin", "Program Files/Shotcut", "Program Files/ffmpeg/bin"):
            yield disk/folder

def media(cfg, root):
    seen = set()
    found = False
    for folder in media_candidates(cfg, root):
        if folder in seen:
            continue
        seen.add(folder)
        exe, probe = folder/"ffmpeg.exe", folder/"ffprobe.exe"
        if not exe.is_file() or not probe.is_file():
            continue
        found = True
        try:
            enc = run([exe, "-hide_banner", "-encoders"]).decode(errors="replace")
            encoders = [s for s in ("libx264", "h264_nvenc", "h264_qsv", "h264_amf")
                        if re.search(r"\b"+s+r"\b", enc)]
            sample = run([exe, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                          "testsrc2=s=1920x1080:r=120:d=0.1", "-f", "lavfi", "-i",
                          "anullsrc=r=48000:cl=stereo:d=0.1", "-vf", "unsharp=5:5:0.3,gblur=sigma=0.4",
                          "-c:v", "libx264", "-threads", "3", "-preset", "ultrafast", "-pix_fmt",
                          "yuv420p", "-c:a", "aac", "-f", "mp4", "-movflags", "frag_keyframe+empty_moov", "pipe:1"])
            streams = json.loads(run([probe, "-v", "error", "-count_frames", "-show_streams",
                                     "-of", "json", "pipe:0"], sample))["streams"]
            video = next(v for v in streams if v["codec_type"]=="video")
            if ((video["width"], video["height"], video["r_frame_rate"], video["codec_name"],
                 int(video["nb_read_frames"])) == (1920,1080,"120/1","h264",12)
                    and any(s["codec_name"]=="aac" for s in streams)):
                return folder.resolve(), encoders, "12 帧 1080p120 H.264 + AAC 内存编解码通过"
        except (OSError, subprocess.SubprocessError, ValueError, StopIteration, KeyError):
            continue
    return None, [], "编码或探测测试失败，请检查 libx264、AAC 和滤镜" if found else "需要同目录的 ffmpeg.exe 和 ffprobe.exe"

def parser_info(exe):
    if not exe.is_file():
        return None
    code = ("import json,sys,struct; from importlib.metadata import version; "
            "from demoparser2 import DemoParser; import numpy, pandas, polars, pyarrow; "
            "assert struct.calcsize('P')==8; "
            "print(json.dumps(dict(demoparser2=version('demoparser2'),numpy=numpy.__version__,"
            "python='.'.join(map(str,sys.version_info[:3])))))")
    try:
        return json.loads(run([exe, "-I","-B","-X","utf8","-c",code], timeout=45))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None

def opencl():
    """Query the installed system ICD, without compiling kernels or changing GPU settings."""
    lib = ct.WinDLL("OpenCL.dll", winmode=0x800)
    ptr, count = ct.c_void_p, ct.c_uint()
    if lib.clGetPlatformIDs(0,None,ct.byref(count)) or not count.value:
        return []
    platforms = (ptr*count.value)()
    if lib.clGetPlatformIDs(count,platforms,None):
        return []
    names = []
    for p in platforms:
        num = ct.c_uint()
        if lib.clGetDeviceIDs(ptr(p),ct.c_ulonglong(4),0,None,ct.byref(num)) or not num.value:
            continue
        devices = (ptr*num.value)()
        if lib.clGetDeviceIDs(ptr(p),ct.c_ulonglong(4),num,devices,None):
            continue
        for d in devices:
            buf = ct.create_string_buffer(1024)
            if not lib.clGetDeviceInfo(ptr(d),0x102b,ct.c_size_t(1024),buf,None):
                names.append(buf.value.decode("utf-8","replace"))
    return names

def gpu():
    try:
        return json.loads(run([sys.executable,"-I","-B","-X","utf8",Path(__file__), "gpu"],timeout=10))
    except (ValueError, OSError,subprocess.SubprocessError):
        return []

if __name__=="__main__" and sys.argv[1:]==["gpu"]:
    try:
        print(json.dumps(opencl()))
    except (OSError,AttributeError):
        print("[]")
