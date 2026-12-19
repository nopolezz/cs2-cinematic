"""Default OpenCL finish on shutter-integrated frames. No game access."""
from pathlib import Path
import ctypes as c
import sys,json,math
here=Path(__file__).resolve().parent

def is_flight(kind,post):
    spec=(post or {}).get("flight")
    return kind=="rotate" and isinstance(spec,dict) and bool(spec)


def settings(kind,custom=None,*,post=None):
    # x,y and two radii in fractions of frame width and height
    defaults={
        "flash_low":([.475,.51,.62,.46],[.515,.49,.63,.44],.95,.065,.027,False),
        "blinded":([.46,.46,.37,.58],[.45,.46,.39,.60],1.9,.14,.033,False),
        "identity":([.427,.46,.35,.62],[.47,.48,.38,.68],1.8,.17,.024,False),
        "shoulder":([.35,.50,.37,.55],[.535,.46,.465,.55],1.45,.135,.037,True),
        "reverse":([.54,.52,.46,.59],[.52,.52,.44,.59],1.45,.135,.018,False),
        "finish":([.5,.46,.35,.58],[.5,.46,.38,.62],1.9,.17,.037,False),
        "pov":([.5,.5,.35,.5],[.5,.5,.35,.5],0,0,.035,False)
    }
    if is_flight(kind,post):
        # Leave both shoulders and distant subjects in focus. A second push
        # would widen the mismatch when the lens comes back to first person.
        defaults[kind]=([.5,.5,.62,.66],[.5,.5,.65,.69],.6,.13,0,False)
    keys=["start","end","blur","lift","push","rack"]
    s=dict(zip(keys,defaults.get(kind,([.5,.5,.46,.59],[.5,.5,.46,.59],1.45,.135,.016,False))))
    if custom is not None:
        if not isinstance(custom,dict) or set(custom)-set(s):
            raise ValueError("未知的精修参数")
        if kind=="pov" and set(custom)-{"push"}:
            raise ValueError("第一人称仅允许推镜强度")
        s.update(custom)
    def valid(x,lo,hi):
        return type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi
    for key in keys[:2]:
        v=s[key]
        if not isinstance(v,list) or len(v)!=4 or not all(valid(x,0 if j<2 else .04,1) for j,x in enumerate(v)):
            raise ValueError("焦点范围无效")
    if type(s["rack"])!=bool or not all(valid(s[k],0,m) for k,m in zip(keys[2:5],(8,.45,.085))):
        raise ValueError("精修参数超出范围")
    return s

def configure(result,custom):
    if not isinstance(custom,dict) or set(custom)-{x["shot"] for x in result["clips"]}:
        raise ValueError("精修参数含缺失的镜头")
    for clip in result["clips"]:
        clip["focus"]=settings(clip["kind"],custom.get(clip["shot"]),post=clip.get("post"))
    result["finish"]="opencl-1"
    result["quality_profile"]="cinematic-v3"


def camera_zoom(kind,n,count):
    """Combine the old plate crop with the OpenCL push in one sampling pass."""
    if kind=="pov":
        return 1.
    def smooth(x):
        x=min(1.,max(0.,x))
        return x*x*(3-2*x)
    rush=0 if kind in ("identity","blinded","finish") else 1-smooth(min(n,count-1-n)/22)
    return 1.056+.012*smooth((n+.5)/count)+.038*rush


def lens_zoom(s,pos,total):
    if s["kind"]=="rotate" and s.get("flight"):
        # 34 output frames on either side at 120 fps, independent of Demo time.
        t=min(1.,max(0.,min(pos,total-1-pos)/34))
        return 1.024+.038*t*t*(3-2*t)
    return camera_zoom(s["kind"],pos,total)


def lens_clock(s,n):
    seq=s.get("sequence")
    if seq and seq["role"] in ("travel","identity","objective","clutch","finish"):
        return n+seq["offset"],seq["frames"]
    return n,s["n"]


P=c.c_void_p
I=c.c_int
Sz=c.c_size_t
ref=c.byref
lib=None
def invoke(name, *args):
    status=getattr(lib,'cl'+name)(*args)
    if status:raise RuntimeError((name,status))
def obj(name,*args):
    func=getattr(lib,'clCreate'+name)
    func.restype=P
    err=I()
    handle=func(*args,ref(err))
    if err.value:raise RuntimeError((name,err.value))
    return P(handle)
class Lens:
    def __init__(self):
        global lib
        import numpy as np
        lib=c.WinDLL("OpenCL.dll",winmode=0x800)
        total=c.c_uint()
        invoke("GetPlatformIDs",0,None,ref(total))
        platforms=(P*total.value)()
        invoke("GetPlatformIDs",total,platforms,None)
        device=P()
        for item in platforms:
            if not lib.clGetDeviceIDs(P(item),4,1,ref(device),None):
                break
        else:
            raise RuntimeError("未发现 OpenCL GPU")
        name=c.create_string_buffer(512)
        invoke('GetDeviceInfo',device,0x102b,512,name,None)
        print(name.value.decode(errors='replace'),file=sys.stderr,flush=True)
        ctx=obj('Context',None,1,ref(device),None,None)
        self.q=obj('CommandQueue',ctx,device,c.c_ulonglong(0))
        source=c.c_char_p((here/'finish.cl').read_bytes())
        program=obj('ProgramWithSource',ctx,1,ref(source),None)
        if lib.clBuildProgram(program,1,ref(device),b'-cl-fast-relaxed-math',None,None):
            msg=c.create_string_buffer(16384)
            invoke('GetProgramBuildInfo',program,device,0x1183,len(msg),msg,None)
            raise ValueError(msg.value.decode())
        def image(w,h,hdr=False):
            fmt=(I*2)(0x10b5 if hdr else 0x10b0,0x10de if hdr else 0x10d2)
            return obj('Image2D',ctx,c.c_ulonglong(1),fmt,Sz(w),Sz(h),Sz(0),None)
        self.planes=[image(1920,1080),image(960,540),image(960,540)]
        sm=image(480,270,True); temp=image(480,270,True); local=image(480,270,True)
        self.size=1920*1080*3//2
        self.out=obj('Buffer',ctx,c.c_ulonglong(2),Sz(self.size),None)
        def kernel(label,*params):
            k=obj('Kernel',program,label.encode())
            for n,v in enumerate(params):invoke('SetKernelArg',k,n,Sz(c.sizeof(v)),ref(v))
            return k
        self.steps=[kernel('down',self.planes[0],sm),kernel('soft',sm,temp,I(1)),kernel('soft',temp,local,I(0))]
        self.main=kernel('finish',*self.planes,local,self.out)
        self.pixels=np.empty(self.size,np.uint8)
    def frame(self,buf,s,n):
        if len(buf)!=self.size:raise ValueError("源帧长度异常")
        org=(Sz*3)(0,0,0)
        for j,(w,h,off) in enumerate([(1920,1080,0),(960,540,2073600),(960,540,2592000)]):
            invoke('EnqueueWriteImage',self.q,self.planes[j],0,org,(Sz*3)(w,h,1),Sz(0),Sz(0),P(c.cast(c.c_char_p(buf),P).value+off),0,None,None)
        for k in self.steps:invoke('EnqueueNDRangeKernel',self.q,k,2,None,(Sz*2)(480,270),None,0,None,None)
        F=c.c_float
        s0=s["focus"]
        dt=min((n-int(x) for x in s["moments"].values()),key=abs,default=-500) if s["kind"]=="pov" else -500
        pos,total=lens_clock(s,n)
        dx,dy=s.get("_flow",{}).get(n,(0,0))
        args=[I(s["kind"]=="pov"),I(s["kind"]=="shoulder"),F(n/max(1,s["n"]-1)),F(dt),
              (F*4)(*s0["start"]),(F*4)(*s0["end"]),F(s0["blur"]),F(s0["lift"]),F(s0["push"]),F(s0["rack"]),
              F(lens_zoom(s,pos,total)),F(dx),F(dy),F(pos/max(1,total-1))]
        for j,val in enumerate(args):
            invoke("SetKernelArg",self.main,5+j,Sz(c.sizeof(val)),ref(val))
        invoke('EnqueueNDRangeKernel',self.q,self.main,2,None,(Sz*2)(1920,1080),None,0,None,None)
        invoke('EnqueueReadBuffer',self.q,self.out,1,Sz(0),Sz(self.size),P(self.pixels.ctypes.data),0,None,None)
        return self.pixels


def main():
    lens=Lens()
    if sys.argv[1:]==["--check"]:
        for kind in ("pov","shoulder"):
            clip=dict(kind=kind,n=1,focus=settings(kind),moments={})
            lens.frame(bytes(lens.size),clip,0)
        return
    clip=json.loads(Path(sys.argv[2]).read_text(encoding="utf-8") if sys.argv[1]=="--params" else sys.argv[1])
    clip["_flow"]={i:(x,y) for i,x,y in clip.get("vectors",[])}
    evidence=dict(frames=0,motion=[],probes=[])
    probe=clip.get("probe",False)
    if probe:
        import numpy as np
    for n in range(clip["n"]):
        buf=sys.stdin.buffer.read(lens.size)
        pixels=lens.frame(buf,clip,n)
        sys.stdout.buffer.write(pixels)
        evidence["frames"]+=1
        if n in clip["_flow"]:
            dx,dy=clip["_flow"][n]
            if dx or dy:
                evidence["motion"].append([n,dx,dy])
        if probe and (n in clip["_flow"] or n in (0,clip["n"]//2,clip["n"]-1)):
            # Same shutter-integrated frame, same lens. Only disable directional sweep.
            sample=pixels[:2073600:7].astype(np.int16)
            change=np.abs(sample-np.frombuffer(buf,np.uint8)[:2073600:7])
            row=dict(n=n,lens_delta=round(float(change.mean()),5))
            if n in clip["_flow"]:
                other=lens.frame(buf,dict(clip,_flow={}),n)
                delta=np.abs(sample-other[:2073600:7])
                row.update(changed=int(np.count_nonzero(delta)),peak=int(delta.max()))
            evidence["probes"].append(row)
    sys.stdout.buffer.flush()
    if sys.argv[1]=="--params":
        Path(sys.argv[2]+".done").write_text(json.dumps(evidence,allow_nan=False),encoding="utf8")

if __name__=="__main__":
    main()
