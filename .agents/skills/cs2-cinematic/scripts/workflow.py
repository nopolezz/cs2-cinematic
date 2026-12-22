"""Offline interaction policies. A route never grants permission to record."""
from __future__ import annotations

import re
import unicodedata


POLICIES = {
    "A": dict(name="AI 自动化速剪", design="内部设计", updates="交付及异常",
              review=None, delivery="1080p120"),
    "B": dict(name="BGM 高光集锦", design="一次全片拍摄方案", updates="关键进度及异常",
              review="1080p120", delivery="4K120"),
    "C": dict(name="单回合叙事", design="初案和逐镜终版", updates="按分镜约定",
              review=None, delivery="1080p120"),
}
NAMES = {"A": r"(?:ai)?(?:自动化?)?速剪|快剪",
         "B": r"(?:bgm|音乐)(?:驱动|向)?(?:高光)?集锦|音乐驱动",
         "C": r"(?:单回合)?叙事(?:型|形)?(?:拍摄|剪辑|短片)?|剧情短片"}
SIGNALS = {
    "A": r"直接(?:给我)?(?:出片|(?:出|交付|剪成|生成)?(?:完整)?(?:成片|成品))|全自动|自动剪|你全权",
    "B": r"卡(?:鼓)?点|踩(?:鼓)?点|鼓点|(?:跟|按|随|配合|围绕|适配|贴合).{0,6}(?:音乐|bgm|节拍|节奏)|"
         r"(?:音乐|bgm).{0,5}(?:为主|主导|节奏|起伏|编排|设计)",
    "C": r"讲(?:好|述|清楚|一个|个)?.{0,8}故事|故事片|电影短片|逐镜(?:头)?设计|先.{0,5}初案",
}


def route(request, mode=None, output=None):
    """Prefer an explicit workflow over keywords. Leave genuinely vague requests open."""
    text = re.sub(r"[ \t]+", "", unicodedata.normalize("NFKC", request).lower())
    clauses = re.split(r"[，。,.;；!?！？\n]|但是|不过|改为|改成", text)
    positive = []
    for clause in clauses:
        # A rejection in one clause must not activate that option.
        positive.append(re.split(r"无需|取消|别|不用|不想|不要|不需要|不必|不卡点|不做|不选|不按", clause)[0])

    def matches(pattern):
        return any(re.search(pattern, part) for part in positive)

    if mode is not None and mode not in POLICIES:
        raise ValueError("工作流需为 A、B 或 C。")
    if not mode:
        explicit = {k for k, pattern in NAMES.items() if matches(pattern)}
        explicit.update(k for k in POLICIES if matches(
            rf"(?:^|工作流|模式|采用|选择|就选){k.lower()}(?:$|模式|工作流|方案)"))
        signals = {k for k, pattern in SIGNALS.items() if matches(pattern)}
        # Automatic execution is compatible with a music-led or narrative brief.
        candidates = explicit or (signals - {"A"}) or signals
        if not candidates and matches(r"(?:剪|做|出|生成|制作|合成).{0,12}(?:高光|集锦)|高光集锦"):
            candidates = {"A"}
        mode = next(iter(candidates)) if len(candidates) == 1 else None
    if not mode:
        return dict(mode=None, question="想直接看成片、按音乐编排，还是讲清一回合的故事？")
    if not output and matches(r"(?:4k|2160p)"):
        output = "4K120"
    elif not output and matches(r"(?:只要|只做|只出|只需|最终|交付|输出|成品).{0,4}(?:1080p|1k)"):
        output = "1080p120"
    if output and output not in ("1080p120", "4K120"):
        raise ValueError("请核对最终交付规格。")
    policy = dict(mode=mode, **POLICIES[mode])
    if output:
        policy["delivery"] = output
    return policy


def next_step(state):
    """State describes work to do, never an instruction to launch or delete."""
    policy = state["workflow"]
    mode = policy["mode"]
    if state["changes"]:
        return "处理待修改范围并复核衔接"
    if state["delivery"]:
        return "已登记交付，待用户确认后另行核对归档范围"
    if state["review"]:
        if not state["approved_cut"]:
            return "等待用户确认整片或提出修改意见"
        return "按已确认整片交付 " + policy["delivery"]
    missing = []
    if mode == "B":
        if not state["music"]:
            missing.append("配乐")
        if state["ideas"] is None:
            missing.append("拍摄想法（可选，问一次即可）")
    if not state["clips"]:
        missing.append("离线定位高光，无法唯一确定时再问用户")
    if missing:
        return "、".join(missing)
    if mode != "A" and not state["approved_design"]:
        if not state["design"]:
            return "给出全片拍摄终版" if mode == "B" else "讨论初案并准备逐镜终版"
        return "等待用户确认本版设计"
    q = state.get("queue")
    if q and q["revision"] == state["revision"]:
        return q["next"]
    return ("核对素材和本次授权，整片制作 " +
            (policy["review"] or policy["delivery"]) + (" 审片版" if policy["review"] else ""))
