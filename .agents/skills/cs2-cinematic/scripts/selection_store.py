"""Immutable revision files and one atomic pointer. A pending write is never active."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
import re
import uuid

from cutlist import require
import setup_env as setup
import storyboard as sb


def put(path,obj):
    setup.checked(path)
    tmp=path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    with tmp.open("x",encoding="utf-8",newline="\n") as f:
        json.dump(obj,f,ensure_ascii=False,allow_nan=False,indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp,path)


@contextmanager
def exclusive(path):
    # OS releases this lock even on process termination. Never break a live writer's lock.
    with setup.checked(path).open("a+b") as f:
        f.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("选片库正在使用，请稍后重试。") from exc
        yield


def valid_id(value):
    return isinstance(value,str) and re.fullmatch("[a-f0-9]{32}",value)


class Store:
    def __init__(self,folder,key):
        self.root=setup.checked(folder)
        self.key=key
        self.pointer=folder/"selection.json"

    def _write(self,state):
        put(self.pointer,dict(state,checksum=sb.digest(state)))

    def _read(self):
        data=sb.read(setup.checked(self.pointer))
        signature=data.pop("checksum")
        require(data["schema"]=="cs2-selection/1" and data["key"]==self.key
                and signature==sb.digest(data),"选片索引损坏或工程不一致。")
        return data

    def _folder(self,uid):
        require(valid_id(uid),"版本编号无效。")
        return setup.checked(self.root/uid)

    def _snapshot(self,ref):
        report=sb.read(setup.checked(self._folder(ref["id"])/"snapshot.json"))
        require(report["key"]==self.key and sb.digest(report)==ref["digest"],"工程快照损坏或串版。")
        return report

    def _event(self,state,uid,action,detail):
        folder=self._folder(uid)
        folder.mkdir()
        put(folder/"decision.json",detail)
        put(folder/"history.json",dict(id=uid,parent=state["head"],action=action,
            time=datetime.now(timezone.utc).isoformat(),before=state["active"],decision=sb.digest(detail)))
        return dict(state,head=uid,pending=None)

    def _recover(self):
        state=self._read()
        if state["pending"] is not None:
            state=self._event(state,uuid.uuid4().hex,"recovered",dict(interrupted=state["pending"]))
            self._write(state)
        return state

    def current(self):
        if not self.root.exists():
            return None
        with exclusive(self.root/"writer.lock"):
            state=self._recover()
            snapshot=self._snapshot(state["active"]) if state["active"] else None
            return state,snapshot

    def update(self,expected,snapshot,detail,verify,*,action="approve"):
        """verify must positively accept the whole snapshot. Exceptions never promote it."""
        require(action in {"init","approve","rollback","recommend"},"未知选片操作。")
        if action=="init":
            self.root.mkdir(parents=True,exist_ok=True)
        with exclusive(self.root/"writer.lock"):
            if action=="init" and not self.pointer.exists():
                require(not any(valid_id(p.name) for p in self.root.iterdir()),"选片索引缺失，请保留已有版本并核查。")
                self._write(dict(schema="cs2-selection/1",key=self.key,head=None,active=None,undo=[],pending=None))
            state=self._recover()
            require(state["head"]==expected,"选片已变化，请重新读取当前版本。")
            active=state["active"]
            require((action=="init")== (active is None),"请先建立基准，不能覆盖已有基准。")
            if action=="rollback":
                require(state["undo"],"已经是最早的版本。")
                target=state["undo"][-1]
                snapshot=self._snapshot(target)
            if action=="recommend":
                snapshot=self._snapshot(active)
            require(snapshot["key"]==self.key,"快照与当前分镜不一致。")
            uid=uuid.uuid4().hex
            self._write(dict(state,pending=uid))
            try:
                new=self._event(state,uid,action,detail)
                if action in ("init","approve"):
                    target=dict(id=uid,digest=sb.digest(snapshot))
                    require(not active or active["digest"]!=target["digest"],"与当前版本完全相同。")
                    put(self._folder(uid)/"snapshot.json",snapshot)
                    snapshot=self._snapshot(target)
                    if active:
                        new["undo"]=state["undo"]+[active]
                    new["active"]=target
                elif action=="rollback":
                    new.update(active=target,undo=state["undo"][:-1])
                require(verify(snapshot) is True,"新版本校验未通过，当前选片不变。")
                require(sb.digest(snapshot)==new["active"]["digest"],"验证期间快照发生变化。")
                self._write(new)
                return new
            except Exception as exc:
                # A failed recovery write (e.g. disk full) leaves the old pointer plus pending ID.
                if self._read()["pending"]==uid:
                    failed=self._event(state,uuid.uuid4().hex,"aborted",
                                       dict(attempt=uid,error=type(exc).__name__,operation=action))
                    self._write(failed)
                raise
