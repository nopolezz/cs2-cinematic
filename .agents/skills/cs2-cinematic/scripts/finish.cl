// Planar YUV420 input. Blur only inside each shot. Distances are in output pixels.
constant sampler_t linearS=CLK_NORMALIZED_COORDS_FALSE|CLK_ADDRESS_CLAMP_TO_EDGE|CLK_FILTER_LINEAR;
#define S(a,b,v) smoothstep((float)(a),(float)(b),(float)(v))
#define V(x,y) (float2)((float)(x),(float)(y))
#define L(img,q) read_imagef(img,linearS,q).x
kernel void down(read_only image2d_t plate,write_only image2d_t dst){
 int2 pos=(int2)(get_global_id(0),get_global_id(1));
 float2 p=convert_float2(pos)*4.f+2.f;
 float y=.25f*(L(plate,p+V(1,1))+L(plate,p+V(-1,1))+L(plate,p+V(1,-1))+L(plate,p-V(1,1)));
 float a=S(.63f,.94f,y);
 write_imagef(dst,pos,(float4)(y,a,y*y,1));
}
kernel void soft(read_only image2d_t src,write_only image2d_t dst,int hor){
 int2 pos=(int2)(get_global_id(0),get_global_id(1));
 float2 p=convert_float2(pos)+.5f;
 float2 d=hor?V(1,0):V(0,1);
 float4 acc=read_imagef(src,linearS,p);float norm=1.f;
 for(int i=1;i<=12;i++){
  float f=i*1.95f,w=native_exp(-f*f*.005f);
  acc+=w*(read_imagef(src,linearS,p+d*f)+read_imagef(src,linearS,p-d*f));norm+=2*w;
 }
 write_imagef(dst,pos,acc/norm);
}
float zone(float2 p,float2 center,float2 radii){
  float2 d=(p-center)/radii;
  return 1.f-S(.41f,1.48f,dot(d,d));
}
float fall(float dt,float life){
  return S(-3,2,dt)*native_exp(-max(dt-2.f,0.f)/life);
}
float ease(float x){return S(0,1,x);}
float disk(read_only image2d_t src,float2 center,float r,float init){
 if(r<.38f)return init;
 float sum=init*1.4f;
 float2 d=V(.198f,0.f);
 for(int j=0;j<28;j++){
   float2 unit=d*sqrt(j+.72f);
   sum+=L(src,center+r*unit);
   d=V(-.737369f*d.x-.67549f*d.y,.67549f*d.x-.737369f*d.y);
 }
 return mix(init,sum*(1.f/29.4f),S(.38f,1.36f,r));
}
// Short, symmetric line exposure, with no samples from neighbouring frames.
float sweep(read_only image2d_t img,float2 p,float2 span,float init){
 if(dot(span,span)<.32f)return init;
 float sum=init*7.f;
 for(int i=1;i<=6;i++){
   float2 d=span*((float)i/6.f);
   sum+=(7.f-i)*(L(img,p-d)+L(img,p+d));
 }
 return sum/49.f;
}
// Coordinates are fractions of the visible image. The two ovals can follow
// different subjects, for instance the shoulder and the distant opponent.
kernel void finish(read_only image2d_t Y,read_only image2d_t U,read_only image2d_t Vv,read_only image2d_t base,global uchar* dst,
 int pov,int shoulder,float t,float dt,float4 nearbox,float4 farbox,float blur,float lightness,float punch,float transfer,float zoom,
 float dx,float dy,float sequenceTime){
 int ix=get_global_id(0),iy=get_global_id(1),offset=iy*1920+ix;
 float2 pp=V(ix+.5f,iy+.5f),delta=pp-V(960,540);
 float hud=pov?S(1160,1380,pp.x)*(1-S(260,400,pp.y)):0.f;
 float reticle=pov?(1-S(15,36,length(delta))):0.f;
 float protect=max(hud,reticle);
 if(protect>=.9999f){
    dst[offset]=convert_uchar_sat_rte(255*L(Y,pp));
    if(((ix|iy)&1)==0){
      float2 cp=floor(pp*.5f)+.5f;int j=(iy/2)*960+(ix/2);
      dst[2073600+j]=convert_uchar_sat_rte(255*L(U,cp));dst[2592000+j]=convert_uchar_sat_rte(255*L(Vv,cp));
    }
    return;
 }
 float kick=fall(dt,7.6f),light=fall(dt,5.f);
 float roll=kick*native_sin(dt*.37f)*.0031f;
 float push=pov?punch*S(-30,-2,dt)*(1-S(6,37,dt)):punch*ease(sequenceTime);
 float move=1.f-protect;
 float2 drift=shoulder?V(2.6f*native_sin(16*t),2.1f*native_sin(29*t))*S(0,.22f,t)*(1-S(.81f,1,t)):V(0,0);
 float2 recoil=V(2.7f*native_sin(dt*.4f),-4.8f*native_cos((dt-2)*.32f))*kick;
 float2 displacement=delta*(1.f/(1.f+push+kick*.021f)-1.f)+V(-delta.y,delta.x)*roll+drift+recoil;
 float2 p=pp+move*displacement;
 float2 coords=p/V(1920,1080);
 if(!pov) p=(p-V(960,540))/zoom+V(960,550);
 float y=L(Y,p),raw=L(Y,pp);
 float4 plane=read_imagef(base,linearS,p*.25f);
 float avg=plane.x,glow=plane.y;
 float k=ease(t);
 float4 focal=mix(nearbox,farbox,k);
 float sub=zone(coords,focal.xy,focal.zw);
 if(transfer>0.f){
   float blend=S(.18f,.84f,t);
   sub=mix(zone(coords,nearbox.xy,nearbox.zw),zone(coords,farbox.xy,farbox.zw),blend);
 }
 float z=blur*(1.f-sub);
 float outer=S(201,980,length(delta));
 if(pov){sub=0.f;z=outer*kick*2.55f;}
 float val=disk(Y,p,z,y);
 // Keep the aiming corridor and weapon readable. Feather both handednesses.
 float2 span=V(0,0);
 if(dx!=0.f || dy!=0.f){
   float protectSubject=sub;
   if(pov){
     float h=clamp((pp.y-540.f)/540.f,0.f,1.f);
     float hand=fabs(fabs(delta.x)-(122.f+389.f*h));
     float weapon=S(503,666,pp.y)*(1.f-S(112.f+166.f*h,238.f+310.f*h,hand));
     protectSubject=max(.93f*weapon,1.f-S(110,525,length(delta)));
   }
   float strength=(1.f-protectSubject)*move*(1.f-.6f*S(.4f,2.6f,z));
   span=V(dx,dy)*strength;
   val=sweep(Y,p,span,val);
 }
 float keep=1.f-S(.3f,4.4f,z);
 // Broad diffuse light, luminance-dependent color balance and microcontrast.
 float a=clamp((val*255.f-16.f)/219.f,0.f,1.f);
 float mid=a*(1-a);
 float loc=clamp((val-avg)*1.164f,-.215f,.215f);
 float deep=1-S(.03f,.40f,a);
 float contrast=mix(.102f,.173f,S(.34f,.70f,avg));
 a+=mid*(contrast*(2*a-1)-.046f)+.010f*deep;
 a+=loc*(.046f+.104f*keep)*S(.018f,.15f,a)*(1-S(.77f,1.f,a));
 a+=.056f*glow*(1-a)+sub*mid*lightness;
 // React to light in the photographed frame; no artificial flashes at the crosshair.
 float spot=zone(p,V(1100,610),V(414,347));
 float muzzle=glow*(pov?spot:0.f)*S(.55f,.88f,y);
 float halo=(1-S(.1f,.86f,a))*glow;
 a+=.089f*muzzle+light*(.012f+.021f*spot)*(1-a);
 a-=outer*mid*(pov?.040f:.058f);
 if(!pov){
   float detail=y-.25f*(L(Y,p+V(1,0))+L(Y,p-V(1,0))+L(Y,p+V(0,1))+L(Y,p-V(0,1)));
   float weight=(.55f+.33f*sub)*(1.f-S(.25f,1.45f,z));
   a+=clamp(detail*weight,-.03f,.03f)*S(.008f,.08f,a)*(1.f-S(.88f,1.f,a));
 }
 float grade=16.f+219.f*clamp(a,0.f,1.f);
 dst[offset]=convert_uchar_sat_rte(mix(grade,raw*255.f,protect));
 if(((ix|iy)&1)==0){
   float2 uvp=(p+.5f)*.5f,uv0=(pp+.5f)*.5f;
   float u=sweep(U,uvp,span*.5f,disk(U,uvp,z*.5f,L(U,uvp)))*255.f-128;
   float v=sweep(Vv,uvp,span*.5f,disk(Vv,uvp,z*.5f,L(Vv,uvp)))*255.f-128;
   float neutral=S(.045f,.27f,a)*(1-S(.73f,.97f,a));
   float warm=S(2,28,v-u);
   float sat=1.044f+.062f*sub-.077f*warm-.092f*S(29,81,length(V(u,v)));
   float shade=1-S(.17f,.52f,a);
   float amber=(light*spot*2.3f+halo*7.f)*neutral;
   u=u*sat+neutral*(shade*2.65f-1.2f)-amber;
   v=v*sat+neutral*(.52f-shade*2.62f)+amber*.83f;
   int j=(iy/2)*960+(ix/2);
   dst[2073600+j]=convert_uchar_sat_rte(mix(128.f+u,255.f*L(U,uv0),protect));
   dst[2592000+j]=convert_uchar_sat_rte(mix(128.f+v,255.f*L(Vv,uv0),protect));
 }
}
