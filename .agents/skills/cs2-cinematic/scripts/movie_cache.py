"""Per-project, recoverable cache. Only completed, matching lossless plates are evictable."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
import re
import shutil
import time
import uuid

from cutlist import require
from media_check import file_digest
from setup_env import checked, commit
from storyboard import digest, read

GIB = 1024**3
SCHEMA = "cs2-lossless-plate/1"
STEM = r"[a-f0-9]{64}-[a-f0-9]{32}"


def directory(root, name):
    d = checked(checked(root)/name)
    d.mkdir(exist_ok=True)
    return d


def save(path, data):
    require(not checked(path).exists() or path.stat().st_nlink==1, "缓存清单不是独立文件。")
    commit(path,json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")))


@contextmanager
def writer(folder):
    """OS releases this lock even if power or the Python process disappears."""
    lock = checked(folder/"render.lock")
    with lock.open("a+b") as f:
        require(os.fstat(f.fileno()).st_nlink==1, "合成锁异常。")
        f.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("本作品已有合成任务，请等待或先核对进程。") from exc
        yield


def plate_key(c, implementation):
    """Only values actually read by Sample, finish and the decoder affect this key."""
    seq = c["sequence"]
    lens = [seq["offset"],seq["frames"]] if seq["role"] in (
        "travel","identity","objective","clutch","finish") else None
    return digest([implementation, c["fingerprints"]["video"], c["kind"], c["fps"],
                   c["first"], c["count"], c["edges"], c["moments"], c["focus"],
                   c["post"].get("shutter",270), c["post"].get("flight"),
                   c["rhythm"]["vectors"],lens])


def capacity(free, occupied, estimate):
    """Small edits keep alternate versions. Large jobs yield older, cheap shots first."""
    usable = max(0,free+occupied-GIB)
    return min(usable//3, max(GIB,estimate*2))


class Bank:
    def __init__(self, folder):
        self.folder = directory(folder,"plates")
        self.items = {}
        self.keep = set()
        self.evicted = 0
        for path in self.folder.glob("*.json"):
            if not re.fullmatch(STEM,path.stem):
                continue
            try:
                if not checked(path).is_file() or path.stat().st_nlink!=1:
                    continue
                row = read(path)
                if self.valid(path,row):
                    self.items[path] = row
            except (OSError,ValueError,TypeError,KeyError,AttributeError):
                continue

    def valid(self,path,row):
        mp4 = checked(path.with_suffix(".mp4"))
        return (row["schema"]==SCHEMA and row["name"]==mp4.name and mp4.is_file()
                and mp4.stat().st_nlink==1 and 0 < mp4.stat().st_size==row["size"]
                and type(row["seconds"]) in (float,int) and row["seconds"]>=0
                and row["seal"]==digest({k:v for k,v in row.items() if k!="seal"}))

    def find(self,key,c):
        for path,row in self.items.items():
            if path.stem[:64]!=key:
                continue
            mp4 = path.with_suffix(".mp4")
            receipt = row["receipt"]
            if (self.valid(path,row) and file_digest(mp4)==row["sha256"]
                    and receipt["frames"]==receipt["sampled"]==c["n"]
                    and receipt["motion"]==c["rhythm"]["vectors"]
                    and receipt["shutter"]==c["post"].get("shutter",270)):
                self.keep.add(path)
                return mp4,receipt
        return None

    def add(self,key,src,receipt,seconds):
        require(re.fullmatch("[a-f0-9]{64}",key), "缓存编号异常。")
        mp4 = self.folder/(key+"-"+uuid.uuid4().hex+".mp4")
        row = dict(schema=SCHEMA,name=mp4.name,size=src.stat().st_size,sha256=file_digest(src),
                   seconds=seconds,receipt=receipt)
        row["seal"] = digest(row)
        src.rename(mp4)
        path = mp4.with_suffix(".json")
        save(path,row)
        self.items[path] = row
        self.keep.add(path)
        return mp4,receipt

    def trim(self,estimate,required=0,*,done=False,free=None):
        used = sum(r["size"] for r in self.items.values())
        available = shutil.disk_usage(self.folder).free if free is None else free
        limit = min(capacity(available,used,estimate),available+used-required-GIB)
        now = time.time()
        def score(path):
            item = self.items[path]
            age = max(0,now-path.stat().st_mtime)/86400
            return (path in self.keep, (1+item["seconds"])/item["size"]/(1+age))
        for path in sorted(self.items,key=score):
            if used <= limit:
                break
            if path in self.keep and not done:
                continue
            row = self.items[path]
            mp4 = path.with_suffix(".mp4")
            if (not checked(path).is_file() or path.stat().st_nlink!=1 or read(path)!=row
                    or not self.valid(path,row) or file_digest(mp4)!=row["sha256"]):
                continue
            mp4.unlink()
            path.unlink()
            del self.items[path]
            self.evicted += row["size"]
            available += row["size"]
            used -= row["size"]
        require(available >= required+GIB, "可用空间不足，已保留通过检查的分段和全部原片。")
        return used
