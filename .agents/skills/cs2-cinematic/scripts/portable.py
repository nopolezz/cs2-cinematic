"""Install pinned portable tools into unoccupied project directories on Windows."""
from __future__ import annotations
import hashlib
from http.client import IncompleteRead, RemoteDisconnected
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import time
import urllib.request
import urllib.error
import zipfile
import probes

TOOLS = {
    "hlae": ("HLAE", "hlae_2_193_2.zip", "https://github.com/advancedfx/advancedfx/releases/download/v2.193.2/",
             9137061, "44eec643c4abbe2965b17a0b5e0a9afce5cb77f437b1907a5dd359c021e0dd86"),
    "media": ("ffmpeg", "ffmpeg-9.1-essentials_build.zip", "https://github.com/GyanD/codexffmpeg/releases/download/9.1/",
              119467219, "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"),
}

def fetch(key, target, packages, offline):
    for attempt in range(3):
        try:
            return _once(key,target,packages,offline,attempt)
        except (TimeoutError, ConnectionError, urllib.error.URLError, IncompleteRead, RemoteDisconnected) as exc:
            if (offline or attempt==2 or
                    (isinstance(exc,urllib.error.HTTPError) and exc.code not in (408,429,500,502,503,504))):
                raise
            # Only retry our own network transfers, never an invalid local package or digest.
            if (packages/TOOLS[key][1]).exists():
                raise
            print(f"{key} 网络请求中断，准备第 {attempt+1} 次重试。",flush=True)
            if target.exists():
                target.rename(target.with_suffix(f".partial{attempt}"))
            time.sleep(2**attempt)

def _once(key, target, packages, offline, attempt):
    _, filename, base, size, digest = TOOLS[key]
    src = packages/filename
    if src.is_file():
        stream = src.open("rb")
    elif offline:
        raise ValueError("离线目录缺少 "+filename)
    else:
        print("下载 "+filename, flush=True)
        url=base+filename
        curl=Path(os.environ["SystemRoot"])/"System32/curl.exe"
        if attempt!=1 and curl.is_file():
            if key=="hlae" and attempt==2:
                url="https://api.github.com/repos/advancedfx/advancedfx/releases/assets/785501148"
            raw=target.with_suffix(f".http{attempt}")
            cmd=[curl,"-q","--fail","--silent","--show-error","--location","--proto","=https",
                 "--proto-redir","=https","--max-time","240","--max-filesize",str(size),
                 "-H","Accept: application/octet-stream","--output",raw,url]
            result=subprocess.run(cmd,stdin=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=260)
            if result.returncode:
                raise urllib.error.URLError(result.stderr.decode(errors="replace").strip()[:300])
            stream=raw.open("rb")
        else:
            stream = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"CS2-Cinematic/0.2"}),timeout=90)
    checksum = hashlib.sha256()
    length = 0
    with stream, target.open("xb") as out:
        if hasattr(stream,"geturl") and not stream.geturl().startswith("https://"):
            raise ValueError("下载未保持 HTTPS，已停止")
        while chunk := stream.read(1024*1024):
            length += len(chunk)
            if length>size:
                raise ValueError(filename+" 大小不符")
            checksum.update(chunk)
            out.write(chunk)
    if length!=size or checksum.hexdigest()!=digest:
        raise ValueError(filename+" 校验不符。请重新获取对应版本，不会运行或解压此文件。")

def unpack(source, dest):
    total=0
    with zipfile.ZipFile(source) as z:
        for info in z.infolist():
            parts=info.filename.replace("\\","/").rstrip("/").split("/")
            if (any(not p or p[-1] in " ." or ":" in p or Path(p).is_reserved() for p in parts)
                    or stat.S_ISLNK(info.external_attr >> 16)):
                raise ValueError("压缩包包含不支持的路径")
            path=dest.joinpath(*parts)
            if not path.resolve().is_relative_to(dest.resolve()):
                raise ValueError("压缩包路径超出安装位置")
            total+=info.file_size
            if total>1024**3:
                raise ValueError("解压大小超限")
            if not info.is_dir():
                path.parent.mkdir(parents=True,exist_ok=True)
                with z.open(info) as src, path.open("xb") as out:
                    shutil.copyfileobj(src,out)

def install(key,local,packages,offline):
    name=TOOLS[key][0]
    target=local/"tools"/name
    if os.path.lexists(target):
        raise ValueError(name+" 目标目录已存在，请检查原有文件，未覆盖。")
    if shutil.disk_usage(local).free<1024**3:
        raise ValueError("当前工作盘不足 1 GiB，请先另选空间充足的位置。")
    with tempfile.TemporaryDirectory(prefix="stage-",dir=local/"tools") as temp:
        archive=Path(temp)/"download.zip"
        folder=Path(temp)/"files"
        fetch(key, archive, packages,offline)
        unpack(archive,folder)
        if key=="hlae":
            if not probes.first([folder],"HLAE.exe","x64/AfxHookSource2.dll"):
                raise ValueError("HLAE 的 Source 2 组件缺失")
        else:
            folder=folder/"ffmpeg-9.1-essentials_build"
            if not probes.media({"ffmpeg_bin":str(folder/"bin")},local.parent)[0]:
                raise ValueError("新 FFmpeg 编解码验证失败")
        # Windows rename refuses an existing target. Only publish a complete verified directory.
        # Windows may retain an image handle briefly after the encoder exits.
        for delay in (0.15,0.35,0.7,1.25,2.5,None):
            try:
                folder.rename(target)
                break
            except PermissionError:
                if delay is None or os.path.lexists(target):
                    raise
                time.sleep(delay)
        print(name+" 已通过校验并放入本项目。",flush=True)
