"""Offline CS2 session guard. Only recovery may replace a live configuration."""
from __future__ import annotations
from contextlib import contextmanager
import argparse
import ctypes as ct
from ctypes import wintypes as w
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid
import winreg

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
import setup_env as setup
import probes

VIDEO="cs2_video.txt"
USER="cs2_user_convars_0_slot0.vcfg"
MACHINE="cs2_machine_convars.vcfg"
KEYS="cs2_user_keys_0_slot0.vcfg"
FILES=(VIDEO,USER,MACHINE,KEYS)
# What CS2 is allowed to persist after a windowed 1080p launch.
DISPLAY={"setting.defaultres":"1920","setting.defaultresheight":"1080",
         "setting.fullscreen":"0","setting.nowindowborder":"0",
         "setting.refreshrate_numerator":"0","setting.refreshrate_denominator":"0"}
AIM={"crosshair":"1","cl_crosshairstyle":"4","cl_crosshair_t":"0",
     "cl_crosshairdot":"0","cl_crosshair_recoil":"0","cl_crosshair_length":"8",
     "cl_crosshair_thickness":"2","cl_crosshair_gap":"4","cl_crosshair_drawoutline":"1",
     "cl_crosshairoutline_r":"0","cl_crosshairoutline_g":"0","cl_crosshairoutline_b":"0",
     "cl_crosshairoutline_a":"150","cl_crosshaircolor_r":"56","cl_crosshaircolor_g":"255",
     "cl_crosshaircolor_b":"82","cl_crosshaircolor_a":"255"}
OBSERVER={"cl_show_observer_crosshair":"0","spec_show_xray":"0"}
PROFILE={VIDEO:DISPLAY,USER:AIM,MACHINE:OBSERVER,KEYS:{}}
PENDING="pending.json"
TOKEN=r"[0-9a-f]{32}"
BASE_ID=76561197960265728

def require(ok,msg):
    if not ok:
        raise ValueError(msg)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def encoded(data):
    return json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2).encode("utf8")

def durable_new(path,data):
    with path.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())

def plain(root,*parts):
    node=setup.checked(root)
    for part in parts:
        node=setup.checked(node/part)
    return node

def read_plain(path):
    setup.checked(path)
    require(path.is_file() and path.stat().st_nlink==1,"文件缺失或存在硬链接，停止操作。")
    return path.read_bytes()

def replace_if_same(path,previous,updated):
    require(read_plain(path)==previous,"写入前检测到并发修改，已暂停恢复。")
    scratch=path.with_name(".cine-"+uuid.uuid4().hex+".tmp")
    durable_new(scratch,updated)
    try:
        require(read_plain(path)==previous,"配置在写入期间发生变化，保留当前文件。")
        os.replace(scratch,path)
    finally:
        if scratch.exists():
            scratch.unlink()
    require(read_plain(path)==updated,"写入后校验失败，保留恢复标记。")

def game_closed():
    require(not game_running(),"CS2 正在运行，等待完全退出后再操作。")

def game_running():
    """Treat process enumeration failure as unsafe. No names or PIDs are persisted."""
    class Entry(ct.Structure):
        _fields_=[("size",w.DWORD),("usage",w.DWORD),("pid",w.DWORD),
                  ("heap",ct.c_size_t),("module",w.DWORD),("threads",w.DWORD),
                  ("ppid",w.DWORD),("priority",w.LONG),("flags",w.DWORD),("exe",w.WCHAR*260)]
    dll=ct.WinDLL("kernel32",use_last_error=True)
    dll.CreateToolhelp32Snapshot.restype=w.HANDLE
    ptr=dll.CreateToolhelp32Snapshot(2,0)
    require(ptr not in (None,ct.c_void_p(-1).value),"无法确认 CS2 进程状态。")
    handle=w.HANDLE(ptr)
    item=Entry()
    item.size=ct.sizeof(item)
    try:
        require(dll.Process32FirstW(handle,ct.byref(item)),"无法读取进程列表。")
        while True:
            if item.exe.lower()=="cs2.exe":
                return True
            if not dll.Process32NextW(handle,ct.byref(item)):
                require(ct.get_last_error()==18,"进程列表读取不完整。")
                return False
    finally:
        dll.CloseHandle(handle)

@contextmanager
def exclusive():
    dll=ct.WinDLL("kernel32",use_last_error=True)
    dll.CreateMutexW.restype=w.HANDLE
    ct.set_last_error(0)
    ptr=dll.CreateMutexW(None,True,"Local\\CS2Cinematic.ProfileGuard.v1")
    err=ct.get_last_error()
    require(ptr,"无法创建配置锁。")
    h=w.HANDLE(ptr)
    try:
        require(err!=183,"已有配置保护会话正在运行。")
        try:
            yield
        finally:
            dll.ReleaseMutex(h)
    finally:
        dll.CloseHandle(h)

def active_user():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r"Software\Valve\Steam\ActiveProcess") as key:
            return int(winreg.QueryValueEx(key,"ActiveUser")[0])
    except OSError:
        return 0

def profiles(steam):
    data=plain(steam,"userdata")
    return sorted(d.name for d in data.iterdir() if re.fullmatch(r"[1-9]\d{0,9}",d.name)
                  and plain(data,d.name,"730","local","cfg",VIDEO).is_file())

def choose(steam,requested=None):
    found=profiles(steam)
    require(found,"没有发现本地 CS2 显示配置。")
    active=active_user()
    if active:
        require(str(active) in found and requested in (None,str(active)),
                "Steam 当前账号和目标配置不一致，已停止。")
        return str(active)
    if requested is not None:
        require(requested in found,"指定账号未找到配置。")
        return requested
    login=plain(steam,"config","loginusers.vdf")
    if login.is_file():
        blocks=re.findall(rb'"(\d{17})"\s*\{([^{}]*)\}',login.read_bytes())
        for flag in (b"MostRecent",b"AutoLogin"):
            users=[str(int(k)-BASE_ID) for k,v in blocks if re.search(rb'"'+flag+rb'"\s*"1"',v,re.I)]
            if users:
                require(len(users)==1 and users[0] in found,"Steam 账号存在歧义，请指定本机账号。")
                return users[0]
    require(len(found)==1,"存在多个 CS2 账号，请指定本机账号。")
    return found[0]

def launch_digest(steam,account):
    cfg=plain(steam,"userdata",account,"config","localconfig.vdf")
    raw=read_plain(cfg)
    # Steam may also store an unrelated apps/730 near the root. Scope the
    # comparison to the canonical per-game settings, never the other section.
    if re.search(rb'(?im)^[ \t]*"UserLocalConfigStore"\s*\{',raw):
        for part in (b'UserLocalConfigStore', b'Software', b'Valve', b'Steam'):
            matches=re.findall(rb'(?ims)^([ \t]*)"'+part+rb'"\s*\{(.*?)^\1\}',raw)
            require(len(matches)==1,"无法唯一定位 Steam 启动设置路径。")
            raw=matches[0][1]
    # Keep support for standalone apps fixtures used in offline rehearsals.
    apps=re.findall(rb'(?ims)^([ \t]*)"apps"\s*\{(.*?)^\1\}',raw)
    blocks=[b for _,a in apps for _,b in re.findall(rb'(?ms)^([ \t]*)"730"\s*\{(.*?)^\1\}',a)]
    require(len(blocks)==1,"无法唯一定位 Steam 的 730 启动设置。")
    opts=re.findall(rb'(?im)^[ \t]*"LaunchOptions"\s*"((?:\\.|[^"\\])*)"',blocks[0])
    require(len(opts)<=1,"启动项存在歧义。")
    return sha(opts[0] if opts else b"")

def match(raw,key):
    pat=rb'(?m)^[ \t]*"'+re.escape(key.encode())+rb'"[ \t]+"([^"\r\n]*)"[ \t]*\r?$'
    hits=list(re.finditer(pat,raw))
    require(len(hits)==1,"缺少或重复设置项 "+key+"，无法安全还原。")
    value=hits[0][1]
    require(re.fullmatch(rb"(?:true|false|-?[0-9]{1,10}(?:\.[0-9]{1,8})?)",value),
            "设置值格式未知，停止处理 "+key)
    return hits[0]

def number(value):
    return {"true":"1","false":"0"}.get(value,value)

def patch(raw,key,value):
    m=match(raw,key)
    return raw[:m.start(1)]+value+raw[m.end(1):]

def recipe(original):
    enter,leave=[],[]
    for name,options in PROFILE.items():
        for key,target in options.items():
            value=number(match(original[name],key)[1].decode("ascii"))
            if name!=VIDEO and value!=target:
                enter.append(key+" "+target)
                leave.append(key+" "+value)
    return {"launch_args":["-windowed","-w","1920","-h","1080"],
            "enter":"; ".join(enter),"leave":"; ".join(leave)}

def restore_plan(original,current):
    result={}
    conflicts=[]
    fields=[]
    for name,options in PROFILE.items():
        fixed=current[name]
        for key,target in options.items():
            old=match(original[name],key)[1]
            now=match(current[name],key)[1]
            if old==now:
                continue
            if number(now.decode("ascii"))==number(old.decode("ascii")):
                continue
            if number(now.decode("ascii"))!=target or number(old.decode("ascii"))==target:
                conflicts.append(key)
                continue
            fixed=patch(fixed,key,old)
            fields.append(key)
        if fixed!=current[name]:
            result[name]=fixed
    require(not conflicts,"配置冲突，未写入。涉及 "+", ".join(conflicts))
    other=[name for name in FILES if result.get(name,current[name])!=original[name]]
    return result,fields,other

class Guard:
    def __init__(self,steam,local,account=None):
        self.steam=steam
        self.local=local
        self.requested=account

    @property
    def vault(self):
        return plain(self.local,"guard")

    @property
    def pending(self):
        return plain(self.vault,PENDING)

    def config(self,account):
        require(isinstance(account,str) and re.fullmatch(r"[1-9]\d{0,9}",account),"账号格式无效。")
        return plain(self.steam,"userdata",account,"730","local","cfg")

    def account(self):
        return choose(self.steam,self.requested)

    def current(self,account):
        cfg=self.config(account)
        return {name:read_plain(plain(cfg,name)) for name in FILES}

    def status(self):
        account=self.account()
        data=self.current(account)
        launch_digest(self.steam,account)
        commands=recipe(data)
        screen={key:match(data[VIDEO],key)[1].decode("ascii") for key in DISPLAY}
        return {"profiles":len(profiles(self.steam)),"display":screen,
                "switch_count":len(commands["enter"].split("; ")) if commands["enter"] else 0,
                "pending":self.pending.exists()}

    def _snapshot(self,arm):
        require(not self.pending.exists(),"存在未完成的会话，先检查恢复计划。")
        game_closed()
        account=self.account()
        data=self.current(account)
        commands=recipe(data)
        launch=launch_digest(self.steam,account)
        token=uuid.uuid4().hex
        self.vault.mkdir(exist_ok=True)
        folder=self.vault/token
        folder.mkdir()
        manifest={"version":1,"session":token,"account":account,"launch":launch,
                  "root":sha(os.fsencode(str(self.steam.resolve()).casefold())),
                  "files":{name:sha(raw) for name,raw in data.items()},
                  "profile":sha(encoded(PROFILE)),"armed":arm}
        for name,raw in data.items():
            durable_new(folder/name,raw)
            require(read_plain(folder/name)==raw,"备份写入验证失败。")
        raw=encoded(manifest)
        durable_new(folder/"manifest.json",raw)
        require(read_plain(folder/"manifest.json")==raw,"备份目录校验失败。")
        game_closed()
        require(account==self.account() and data==self.current(account)
                and launch==launch_digest(self.steam,account),"备份过程中配置发生变化，请重新检查。")
        if arm:
            pointer=encoded({"session":token,"sha256":sha(raw)})
            stage=self.vault/(token+".ready")
            durable_new(stage,pointer)
            stage.rename(self.pending)
        return token,commands

    def backup(self):
        with exclusive():
            return self._snapshot(False)[0]

    @contextmanager
    def recording(self):
        """For an authorized offline capture adapter. Caller must await CS2 termination."""
        with exclusive():
            token,commands=self._snapshot(True)
            session={"session":token,**commands}
            try:
                yield session
            finally:
                session["result"]=self._recover(token)

    def _load(self):
        require(self.pending.is_file(),"没有待恢复的会话。")
        pointer_raw=read_plain(self.pending)
        pointer=json.loads(pointer_raw)
        require(isinstance(pointer,dict) and isinstance(pointer.get("session"),str)
                and re.fullmatch(TOKEN,pointer["session"]),"会话标记损坏。")
        token=pointer["session"]
        folder=plain(self.vault,token)
        raw=read_plain(plain(folder,"manifest.json"))
        require(sha(raw)==pointer.get("sha256"),"备份清单校验失败。")
        manifest=json.loads(raw)
        require(manifest["session"]==token and manifest["version"]==1 and manifest["armed"] is True
                and manifest["profile"]==sha(encoded(PROFILE)),"会话与当前版本不兼容。")
        require(manifest["root"]==sha(os.fsencode(str(self.steam.resolve()).casefold())),
                "Steam 路径改变，已停止。")
        original={name:read_plain(plain(folder,name)) for name in FILES}
        require(manifest["files"]=={n:sha(v) for n,v in original.items()},"备份校验失败，未还原。")
        return token,pointer_raw,manifest,original

    def _recover(self,apply_token=None):
        token,pointer_raw,manifest,original=self._load()
        account=manifest["account"]
        require(account==self.account(),"当前账号不同，未恢复。")
        current=self.current(account)
        updates,fields,other=restore_plan(original,current)
        launch_ok=launch_digest(self.steam,account)==manifest["launch"]
        summary={"session":token,"fields":fields,"other_files":other,"launch_match":launch_ok,
                 "restored":False,"pending":True}
        if apply_token is None:
            return summary
        require(apply_token==token,"会话已切换，必须重新预览。")
        require(launch_ok,"Steam 启动项发生变化，保留现场并停止。")
        def check(expected):
            game_closed()
            require(account==self.account() and read_plain(self.pending)==pointer_raw
                    and launch_digest(self.steam,account)==manifest["launch"] and self.current(account)==expected,
                    "账号、配置或启动项在恢复期间发生变化，保留待恢复标记。")
        check(current)
        # Preflight all files before the first write. Each step is repeatable after interruption.
        for name,updated in updates.items():
            check(current)
            replace_if_same(plain(self.config(account),name),current[name],updated)
            current[name]=updated
        check(current)
        remaining,_,other=restore_plan(original,current)
        require(not remaining,"恢复后仍有录制参数残留。")
        summary.update(restored=True,pending=False,other_files=other,exact=not other)
        folder=plain(self.vault,token)
        setup.commit(folder/"result.json",encoded(summary).decode("utf8"))
        check(current)
        self.pending.rename(folder/"completed.json")
        return summary

    def recover(self,token=None):
        with exclusive():
            return self._recover(token)

def rehearse(guard):
    """Use only copies of the 4 affected files. No real Steam tokens in the test fixture."""
    account=guard.account()
    before=guard.current(account)
    launch=launch_digest(guard.steam,account)
    with tempfile.TemporaryDirectory(prefix="cs2-guard-") as temp:
        root=Path(temp)
        steam=root/"fixture"
        work=root/"session"
        work.mkdir()
        mock_id="42"
        class Rehearsal(Guard):
            def account(self):
                return mock_id
        test=Rehearsal(steam,work)
        cfg=test.config(mock_id)
        cfg.mkdir(parents=True)
        for name,raw in before.items():
            durable_new(cfg/name,raw)
        config=steam/"userdata"/mock_id/"config"
        config.mkdir()
        durable_new(config/"localconfig.vdf",b'"apps"\n{\n\t"730"\n\t{\n\t}\n}\n')
        def simulate():
            for name,options in PROFILE.items():
                raw=before[name]
                for key,value in options.items():
                    old=match(raw,key)[1].decode("ascii")
                    if number(old)!=value:
                        val=("true" if value=="1" else "false") if old in ("true","false") else value
                        raw=patch(raw,key,val.encode("ascii"))
                if raw!=before[name]:
                    (cfg/name).write_bytes(raw)
        with test.recording() as run:
            simulate()
        require(run["result"]["exact"] and before==test.current(mock_id),"正常退出恢复演练失败。")
        with exclusive():
            token,_=test._snapshot(True)
            simulate()
        restarted=Rehearsal(steam,work)
        preview=restarted.recover()
        require(token==preview["session"],"中断恢复演练未定位到原会话。")
        result=restarted.recover(token)
        require(result["exact"] and before==test.current(mock_id) and not test.pending.exists(),
                "中断后恢复演练失败。")
    require(before==guard.current(account) and launch_digest(guard.steam,account)==launch,
            "演练期间真实配置发生外部变化，请复查。")
    return {"normal":"pass","restart":"pass","restored_fields":len(preview["fields"]),
            "files":len(before),"original_unchanged":True}

def audit(guard):
    if guard.pending.exists():
        print("发现尚未完成的录制会话。只预览，不写入游戏配置。")
        info=guard.recover()
        print("待恢复项目　"+("、".join(info["fields"]) or "无"))
        print("其他差异　"+("、".join(info["other_files"]) or "无"))
        print("启动项　"+("一致" if info["launch_match"] else "已改变，请核对"))
        print("请由 Codex 核对会话并确认恢复范围。")
        return 6
    info=guard.status()
    d=info["display"]
    mode="全屏" if d["setting.fullscreen"]=="1" else "窗口"
    denom=int(d["setting.refreshrate_denominator"])
    hz=round(int(d["setting.refreshrate_numerator"])/denom,3) if denom else 0
    print("CS2 Cinematic · 配置保护演练")
    print(f"找到 {info['profiles']} 份本地配置，已定位目标账号。")
    print(f"当前显示　{d['setting.defaultres']} × {d['setting.defaultresheight']}　{mode}　"+
          (f"{hz:g} Hz" if hz else "系统刷新率"))
    print(f"计划录制　1920 × 1080 窗口，临时调整 {info['switch_count']} 个准星及观战参数。")
    result=rehearse(guard)
    print(f"演练通过　正常退出和中断恢复均已校验，{result['files']} 个配置副本逐字节一致。")
    print("未启动游戏。真实配置只读，演练文件已清理。")
    return 0

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("status","backup","preview","recover","rehearse","audit"),default="status",nargs="?")
    p.add_argument("--account",help="仅在账号无法唯一识别时使用本地 Steam 账号编号")
    p.add_argument("--apply",metavar="SESSION",help="只恢复刚刚预览过的未完成会话")
    args=p.parse_args(argv)
    if bool(args.apply)!=(args.action=="recover"):
        p.error("recover 必须指定 --apply 会话编号，其他操作不接受此选项。")
    try:
        require((setup.ROOT/"Start.cmd").is_file(),"请保留完整项目结构。")
        local=setup.owned(setup.ROOT,args.action=="backup")
        steam=probes.locations(setup.ROOT,setup.settings(local))["steam"]
        require(steam,"未定位 Steam。")
        guard=Guard(steam,local,args.account)
        if args.action=="audit":
            return audit(guard)
        if args.action=="status":
            result=guard.status()
        elif args.action=="backup":
            result={"backup":guard.backup(),"pending":False}
        elif args.action=="rehearse":
            result=rehearse(guard)
        else:
            result=guard.recover(args.apply)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 6 if result.get("pending") else 0
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print("配置保护已停止。"+(str(exc) if isinstance(exc,ValueError) else
              type(exc).__name__+"，请检查本地配置和备份。"),file=sys.stderr)
        return 1

if __name__=="__main__":
    sys.exit(main())
