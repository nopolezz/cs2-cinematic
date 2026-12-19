"""03-1. Convert reviewed evidence to bounded proposals. Never applies changes."""
from copy import deepcopy
import math
import finish
import post
from cutlist import RATE,require
from repair_camera import permitted

CAMERA={"obstruction","wall","ground","close","small","framing"}
TECH={"damaged","wrong_player","missing_action"}
NORMAL={"normal","weapon","hud","actor","light","parallax"}
POST={"dark","bright","focus","small","framing","hold","pace","audio"}
ISSUES=CAMERA|TECH|NORMAL|POST
LABEL={"keep":"保留","review":"复看","post":"后期预案","camera":"机位预案",
       "source":"原片问题","blocked":"受保护，需讨论"}
FIELD={"dark":"grade","bright":"grade","focus":"focus","small":"focus",
       "framing":"focus","pace":"pace","hold":"cut"}


def verified(data,review,signature):
    if data is None:
        return {}
    require(set(data)=={"schema","review_digest","observations"}
            and data["schema"]=="cs2-observations/1" and data["review_digest"]==signature
            and isinstance(data["observations"],list),"复核意见与本次质检不匹配。")
    output={}
    for item in data["observations"]:
        require(isinstance(item,dict) and {"index","source","first","last","issue","evidence"}<=set(item)
                and set(item)<={"index","source","first","last","issue","evidence","offset","factor","edge"},
                "复核记录字段不完整或未知。")
        i=item["index"]
        require(type(i) is int and 1<=i<=len(review["clips"]),"复核片段序号无效。")
        c=review["clips"][i-1]
        require(c["source"]==item["source"] and type(item["first"]) is int and type(item["last"]) is int
                and c["first"]<=item["first"]<=item["last"]<c["first"]+c["count"],"意见所指原片或帧号不符。")
        require(item["issue"] in ISSUES and isinstance(item["evidence"],str) and 0<len(item["evidence"].strip())<=500,
                "需要可复查的画面依据。")
        if "offset" in item:
            v=item["offset"]
            require(item["issue"] in ("focus","framing") and isinstance(v,list) and len(v)==2 and
                    all(post.valid(x,-1,1) for x in v),"位置偏移必须是有限的画面宽高比例。")
        if "factor" in item:
            require(item["issue"] in ("small","dark","bright","pace","hold")
                    and post.valid(item["factor"],.001,10),"修正量无效。")
        if "edge" in item:
            require(item["issue"]=="hold" and item["edge"] in ("start","end"),"只能微调首尾。")
        output.setdefault(i,[]).append(item)
    return output


def result(level,action,why,**extra):
    return dict(level=level,action=action,why=why,**extra)


def post_plan(s,d,c,item):
    issue=item["issue"]
    if s["kind"]=="pov" and issue in ("focus","framing","small"):
        return result(2,"blocked","第一人称保留准星和原生 HUD，不自主重构图。")
    if issue=="audio":
        return result(2,"post","复核开火与原速声音锚点，保留 BGM 和切点，禁止拉伸原声。",
                      proposal=dict(kind="audio_review",preserve_speed=True))
    key=FIELD[issue]
    locks=" ".join(d["locks"]).lower()
    terms=dict(focus=("焦点","推镜不变","不裁切","不缩放","构图不变"),grade=("曝光","色彩","光色"),
               cut=("切点","节奏","时长"),pace=("节奏","变速","原速"))
    if key not in d["allow"] or any(w in locks for w in terms[key]):
        return result(2,"blocked","该项未获分镜允许或有保留要求。")
    original=d.get("post",{})
    patch=deepcopy(original)
    def proposal(kind,**values):
        return result(1,"post","仅提出参数，先检查画质、主体边缘和前后衔接。",proposal=dict(kind=kind,**values))
    if issue in ("dark","bright"):
        ev=item.get("factor",.2)
        if ev>.3:
            return result(2,"review","曝光需求超过 0.3 EV，需确认是否有高光或暗部损失。")
        return proposal("exposure",ev=ev if issue=="dark" else -ev)
    if issue in ("focus","framing","small"):
        focus=finish.settings(s["kind"],deepcopy(original.get("focus")),post=original)
        if issue=="small":
            factor=item.get("factor")
            if factor is None or not 1<factor<=1.08:
                return None
            push=(1+focus["push"])*factor-1
            if push>.08:
                return None
            focus["push"]=round(push,5)
        else:
            if not item.get("offset") or not any(item["offset"]):
                return None if issue=="framing" else result(2,"review","需提供主体与焦区的实际偏移。")
            dx,dy=item["offset"]
            if max(abs(dx),abs(dy))>.04:
                return None if issue=="framing" else result(2,"review","焦区偏移超出保守范围。")
            if issue=="framing":
                zoom=max(1+focus["push"],1/(1-2*max(abs(dx),abs(dy))))
                if zoom>1.08:
                    return None
                return proposal("reframe",offset=[dx,dy],additional_zoom=round(zoom,6),single_resample=True)
            for k in ("start","end"):
                a,b,w,h=focus[k]
                if not (0<=a+dx<=1 and 0<=b+dy<=1):
                    return result(2,"review","移动后焦点将出画。")
                focus[k]=[round(a+dx,6),round(b+dy,6),w,h]
        patch["focus"]=focus
    else:
        if d.get("protection") or c.get("multiple") or s["priority"]=="A" or d.get("direct_next") or d.get("locks"):
            return result(2,"review","保护击杀、连续原片和指定衔接，不自动调整时钟。")
        if issue=="hold":
            edge=item.get("edge")
            seconds=item.get("factor")
            if not edge or not seconds or seconds>.15 or "trim" in patch:
                return result(2,"review","首尾位置、已有裁切或时长不支持微调。")
            ticks=math.floor(seconds*RATE)
            if (edge=="start" and item["first"]!=c["first"]) or (edge=="end" and item["last"]!=c["first"]+c["count"]-1):
                return result(2,"review","复核区间没有触及所选片段首尾。")
            if ticks>math.floor((item["last"]-item["first"]+1)*RATE/c["fps"]):
                return result(2,"review","裁切超过已复核的停顿长度。")
            a=max(s["in_tick"],round(c["origin"]+c["first"]*RATE/c["fps"]))
            b=min(s["out_tick"]+1,round(c["origin"]+(c["first"]+c["count"])*RATE/c["fps"]))
            if edge=="start":
                a+=ticks
            else:
                b-=ticks
            if not ticks or not a+2<=s["event_tick"]<b-2 or b-a<8:
                return result(2,"review","切点过于接近动作锚点，保留原区间。")
            patch["trim"]=[a,b]
        else:
            factor=item.get("factor")
            if not factor or not .85<=factor<=1.15 or factor==1 or "pace" in patch:
                return result(2,"review","变速需求超出限制或已有速度曲线。")
            patch["pace"]=[[0,1],[.25,factor],[.75,factor],[1,1]]
    post.validate_shot(s,patch)
    return proposal("post_patch",post=patch)


def decision(s,d,c,item):
    issue=item["issue"]
    if issue in NORMAL:
        return result(0,"keep","复看支持保留该区间，原始证据继续保留。")
    if issue in TECH:
        return result(3,"source","检查现有备选、原片完整性和事件覆盖。无可用素材才考虑重新采集。")
    if issue in POST:
        p=post_plan(s,d,c,item)
        if p is not None:
            return p
    if s["kind"]=="pov":
        return result(2,"review","不能将第一人称自动改为第三人称。")
    if not permitted(d):
        return result(2,"blocked","原机位锁定，或没有可调的高度、距离和视场角。")
    return result(2,"camera","优先检查已有备选，再预检相同镜头语言下的参数变化。",issue=issue)
