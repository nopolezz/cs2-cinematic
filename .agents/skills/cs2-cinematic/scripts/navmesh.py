"""Read only the embedded v36 navigation polygons. Never extract game files."""
from collections import defaultdict
from functools import lru_cache
import math
import re
import struct
import zlib


def check(ok):
    if not ok:
        raise ValueError("导航数据格式不支持或校验失败")


def embedded(file,name):
    with file.open("rb") as stream:
        sig,ver,size=struct.unpack("<3I",stream.read(12))
        check((sig,ver)==(0x55aa1234,2) and 0<size<=16*1024**2)
        stream.seek(28)
        tree=stream.read(size)
        check(len(tree)==size)
        i=0
        def word():
            nonlocal i
            j=tree.index(0,i)
            v=tree[i:j]
            i=j+1
            return v
        while ext:=word():
            while directory:=word():
                while stem:=word():
                    crc,pre,index,offset,length,end=struct.unpack_from("<IHHIIH",tree,i)
                    i+=18
                    check(end==65535 and i+pre<=size)
                    if (ext,directory,stem)==(b"nav",b"maps",name.encode("ascii")):
                        check(index==0x7fff and 0<length+pre<=16*1024**2)
                        stream.seek(28+size+offset)
                        raw=tree[i:i+pre]+stream.read(length)
                        check(len(raw)==length+pre and zlib.crc32(raw)==crc)
                        return raw
                    i+=pre
        raise ValueError("未找到内嵌地图导航网格")


def polygons(raw):
    check(struct.unpack_from("<II",raw)==(0xfeedface,36) and raw[141:145]==b"\0\xdd\xee\xff")
    n=struct.unpack_from("<I",raw,145)[0]
    check(3<=n<=100000)
    vertices=list(struct.iter_unpack("<fff",raw[149:149+12*n]))
    check(len(vertices)==n and all(abs(v)<65536 for p in vertices for v in p))
    pos=149+n*12
    count=struct.unpack_from("<I",raw,pos)[0]
    check(0<count<=100000)
    pos+=4
    for _ in range(count):
        k=raw[pos]
        check(3<=k<=12)
        indices=struct.unpack_from("<%dI"%k,raw,pos+1)
        check(max(indices)<n)
        yield [vertices[j] for j in indices]
        pos+=5+4*k


class Floor:
    """XY spatial index with barycentric floor heights. Empty cells imply uncertainty."""
    def __init__(self,faces):
        self.cells=defaultdict(list)
        budget=1500000
        for pts in faces:
            for j in range(1,len(pts)-1):
                a,b,c=pts[0],pts[j],pts[j+1]
                u,v=math_vector(a,b),math_vector(a,c)
                d=u[0]*v[1]-u[1]*v[0]
                if abs(d)<.001:
                    continue
                tri=(a,u,v,d)
                x,y=(range(math.floor(min(p[i] for p in (a,b,c))/64),
                           math.floor(max(p[i] for p in (a,b,c))/64)+1) for i in (0,1))
                budget-=len(x)*len(y)
                check(budget>=0)
                for ix in x:
                    for iy in y:
                        self.cells[ix,iy].append(tri)
        check(bool(self.cells))
        self.heights=lru_cache(maxsize=60000)(self._heights)

    def _heights(self,x,y):
        for_tri=self.cells.get((x//64,y//64),())
        levels=[]
        for a,u,v,d in for_tri:
            dx,dy=x-a[0],y-a[1]
            # (dx, dy) = s * u.xy + t * v.xy. Use the same weights for Z.
            s=(dx*v[1]-dy*v[0])/d
            t=(dy*u[0]-dx*u[1])/d
            if min(s,t,1-s-t)>=-1.e-5:
                levels.append(a[2]+s*u[2]+t*v[2])
        return levels

    def support(self,point):
        x,y,z=point
        heights=self.heights(round(x),round(y))
        return any(3<=z-h<=100 for h in heights)


def math_vector(a,b):
    return tuple(y-x for x,y in zip(a,b))


def load(cs2,name):
    if not cs2 or not re.fullmatch("[a-zA-Z0-9_]{1,64}",name):
        return None,"地图路径不可用，仅检查构图"
    try:
        file=cs2/"game/csgo/maps"/(name+".vpk")
        if file.resolve().parent!=(cs2/"game/csgo/maps").resolve():
            return None,"忽略目录外的地图"
        raw=embedded(file,name)
        return Floor(polygons(raw)),"导航网格 v36 · %08x"%zlib.crc32(raw)
    except (ValueError,OSError,IndexError,struct.error):
        return None,"缺少兼容导航网格，仅检查构图"
