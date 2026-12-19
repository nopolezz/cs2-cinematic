"""Private location hints for verified demos; no paths from shared plans are opened."""
from pathlib import Path
import re

import setup_env as setup
from demo_index import need


def pointer(local, digest):
    need(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest),
         "计划中的 Demo 校验值无效。")
    return setup.checked(setup.checked(local/"cache")/("demo-"+digest+".path"))


def local_demo(path):
    return (path.is_absolute() and not str(path).startswith(("\\\\","//"))
            and path.suffix.lower()==".dem" and ":" not in str(path)[len(path.drive):])


def remember(local, digest, path):
    """Call only after inspect_demo or Rhythm has verified the file contents."""
    source = path.absolute()
    if local_demo(source):
        hint = pointer(local, digest)
        hint.parent.mkdir(exist_ok=True)
        setup.commit(hint, str(source))


def locate(local, plan, explicit=None):
    """Resolve a candidate. Rhythm verifies the full SHA-256 before parsing it."""
    if explicit is not None:
        path = explicit.absolute()
        need(local_demo(path) and path.is_file(), "请指定本机可读的原始 .dem。")
        return path
    hint = pointer(local, plan["sha256"])
    if hint.is_file():
        path = Path(hint.read_text(encoding="utf-8"))
        if local_demo(path) and path.is_file():
            return path
    # Older workspaces may only have a basename. Never follow paths from plan.json.
    name = plan.get("demo", "")
    if (isinstance(name, str) and name and not any(c in name for c in "/\\:")
            and Path(name).suffix.lower()==".dem" and not Path(name).is_reserved()):
        candidate = setup.checked(setup.checked(local/"demos")/name)
        if candidate.is_file():
            return candidate
    raise ValueError("找不到对应的原始 Demo。请用 --rhythm-demo 指定移动后的 .dem，"
                     "或恢复到 .local/demos。未切换到旧版变速。")
