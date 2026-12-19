using System;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Globalization;
// YUV420, planar limited range. Process shots independently: no temporal mixing across cuts.
unsafe class Sample {
 const int W=1920,H=1080,Size=W*H*3/2;
 static int frames;
 static string kind;
 static int[] beats;
 static int pop;
 static bool portrait;
 static bool pov;
 // Only --base needs CPU framing. The default GPU pass combines both transforms.
 static bool baseCamera;
 const int Slots=16;
 static byte[][] ring=Enumerable.Range(0,Slots).Select(i=>new byte[Size]).ToArray();
 static byte[] blend=new byte[Size],dst=new byte[Size];
 static int[] wt=new int[Slots];
 static byte[][] lut=new byte[3][];
 static double Clamp(double t){return Math.Max(0,Math.Min(1,t));}
 static double S(double t){t=Clamp(t);return t*t*(3-2*t);}
 static double Bell(double t){return Math.Exp(-t*t);}

 static byte Clip(double x){return (byte)Math.Max(0,Math.Min(255,x+.5));}
 static void Grade(){
  bool portraitShade=kind=="identity" || kind=="shoulder";
  bool orange=baseCamera && portraitShade;
  double sat=baseCamera?(orange?.88:1.05):1.07;
  double exposure=pov?1.009:(baseCamera?(orange?.971:.981):1.002);
  for(int p=0;p<3;p++){
   byte[] tab=lut[p]=new byte[256*256];
   for(int a=0;a<256;a++)for(int b=0;b<256;b++){
    double v;
    if(p==0){
     double l=Clamp((b-16)/219.0);
     double curve=l+.105*l*(1-l)*(2*l-1)+.016*(1-l)+.020*l*(1-l);
     // Preserve the suit and weapon silhouette in shaded approach shots.
     if(portraitShade || kind=="reverse" || kind=="approach")
       curve+=(baseCamera?.038:.014)*S(l/.085)*(1-S((l-.10)/.40));
     double shade=1-(pov?.063:(baseCamera?.105:.067))*Math.Pow(a/255.0,1.35);
     v=16+219*curve*exposure*shade;
    }else{
     double l=Clamp((a-16)/219.0);
     double shadow=1-S((l-.04)/.57);
     double opacity=S(l/.14)*(1-S((l-.88)/.15));
     double shift=p==1?(orange?3:1.0)+3.2*shadow:(orange?-2.5:-.8)-3.9*shadow;
     v=128+(b-128)*sat+shift*opacity;
    }
    tab[256*a+b]=Clip(v);
   }
  }
 }
 static void Integrate(int first,int count){
  if(count==1){Buffer.BlockCopy(ring[first%Slots],0,blend,0,Size);return;}
  byte[] a=ring[first%Slots],b=ring[(first+1)%Slots],c=ring[(first+2)%Slots],d=ring[(first+3)%Slots];
  int wa=wt[0],wb=wt[1],wc=wt[2],wd=wt[3];
  Parallel.For(0,24,k=>{
    int lo=k*(Size/24),hi=lo+Size/24;
    fixed(byte* x=a,y=b,z=c,w=d,o=blend){
     if(count==2)for(int j=lo;j<hi;j++)o[j]=(byte)((x[j]*wa+y[j]*wb+128)>>8);
     else if(count==3)for(int j=lo;j<hi;j++)o[j]=(byte)((x[j]*wa+y[j]*wb+z[j]*wc+128)>>8);
     else if(count==4)for(int j=lo;j<hi;j++)o[j]=(byte)((x[j]*wa+y[j]*wb+z[j]*wc+w[j]*wd+128)>>8);
     else for(int j=lo;j<hi;j++){int s=128;for(int m=0;m<count;m++)s+=ring[(first+m)%Slots][j]*wt[m];o[j]=(byte)(s>>8);}
    }
  });
 }
 static int Pixel(byte* plane,int w,int rx,int ry){
   int ax=rx&255,ay=ry&255;
   byte* r=plane+(ry>>8)*w+(rx>>8);
   int u=(r[0]<<8)+(r[1]-r[0])*ax,v=(r[w]<<8)+(r[w+1]-r[w])*ax;
   return ((u<<8)+(v-u)*ay+32768)>>16;
 }
 static void Finish(int frame){
  double t=(frame+.5)/frames,enter=1-S(frame/22.0),exit=1-S((frames-1-frame)/22.0);
  double impulse=0;
  for(int i=0;i<beats.Length;i++)impulse=Math.Max(impulse,Bell((frame-beats[i])/9.5));
  double rush=portrait?0:Math.Max(enter,exit);
  double zoom=baseCamera?1.056+.012*S(t)+.038*rush+.012*impulse:1;
  double rad=pov?.007*impulse:(baseCamera?.026*rush+.010*impulse:0);
  double lateral=baseCamera && (kind=="rotate" || kind=="runner")?rush*11:0;
  double flash=pop<0?0:S((frame-pop+6)/7.0)*Math.Exp(-Math.Max(0,frame-pop-1)/10.0);
  int lift=(int)(impulse*5.0+.5);
  bool edge=rad>.001||lateral>1;
  int[] xs=new int[W],xx=new int[W],dd=new int[W];
  for(int x=0;x<W;x++){
   double q=(x-959.5)/960;
   xs[x]=(int)Math.Round(((x-959.5)/zoom+959.5)*256);
   xx[x]=(int)(q*q*129);dd[x]=(int)(256*(q*960*rad+lateral));
  }
  Parallel.For(0,H+H,y0=>{
   int p=y0<H?0:(y0<H+540?1:2),y=p==0?y0:y0-H-(p-1)*540;
   int sc=p==0?1:2,w=W/sc,h=H/sc,off=p==0?0:W*H+(p-1)*W*H/4;
   double q=(y-(h-1)*.5)/(h*.5);
   int iy=baseCamera?(int)Math.Round(((y-(h-1)*.5)/zoom+(h-1)*.5+10.0/sc)*256):y*256;
   int ry=(int)(q*q*126),dy=(int)(q*rad*h*128);
   fixed(byte* raw=blend,output=dst,table=lut[p]){
    byte* b=raw+off; byte* dest=output+off+y*w;
    for(int x=0;x<w;x++){
     int j=x*sc,dist=xx[j]+ry;
     int baseY=raw[(y*sc)*W+j];
     if(pov && (Math.Abs(j-960)<13&&Math.Abs(y*sc-540)<13)){
       dest[x]=b[y*w+x];continue;
     }
     int rx=xs[j]/sc;
     int val=baseCamera?Pixel(b,w,rx,iy):b[y*w+x];
     int protect=pov?Math.Max(0,Math.Min(100,Math.Min(j-1270,335-y*sc))):0;
     if(edge && dist>18 && protect<100){
       int amount=Math.Min(160,dist-18);
       if(protect>0)amount=amount*(100-protect)/100;
       int dx=dd[j]/sc*amount/160,dv=dy*amount/160;
       if(Math.Abs(dx)+Math.Abs(dv)>120){
         int tot=val;
         for(int k=1;k<=6;k++){
           int u=rx-dx*k/6,v=iy-dv*k/6;
           if(u<0)u=0;if(u>((w-2)<<8))u=(w-2)<<8;
           if(v<0)v=0;if(v>((h-2)<<8))v=(h-2)<<8;
           tot+=Pixel(b,w,u,v);
         }
         val=(tot+3)/7;
       }
     }
     // Elliptical focus falloff in screen space. Never sample across the frame boundary.
     if(baseCamera && dist>29){
       int r=(portrait?4:2)*256/sc;
       int lx=Math.Max(0,rx-r),hx=Math.Min((w-2)<<8,rx+r);
       int ly=Math.Max(0,iy-r),hy=Math.Min((h-2)<<8,iy+r);
       int blurred=Pixel(b,w,lx,iy)+Pixel(b,w,hx,iy)+Pixel(b,w,rx,ly)+Pixel(b,w,rx,hy)
                  +Pixel(b,w,(rx+lx)/2,(iy+ly)/2)+Pixel(b,w,(rx+hx)/2,(iy+hy)/2)
                  +Pixel(b,w,(rx+lx)/2,(iy+hy)/2)+Pixel(b,w,(rx+hx)/2,(iy+ly)/2);
       val+=((blurred>>3)-val)*Math.Min(82,(dist-29)*2)/100;
     }
     int l=p==0?dist:baseY;
     int color=table[(l<<8)+val]+(p==0?lift:0);
     if(protect>0)color+=(val-color)*protect/100;
     if(flash>.001){
       double ax=(j-960)/1080.0,ay=(y*sc-695)/1080.0,r=ax*ax+ay*ay;
       double light=flash*(baseCamera
         ? .62/(1+4.1*r)+.91/(1+80*r)+.32/(1+2200*ay*ay+3*ax*ax)
         : .19/(1+5*r)+.94/(1+148*r)+.30/(1+2600*ay*ay+8*ax*ax));
       color+=(int)(((p==0?235:128)-color)*Math.Min(.85,light*.74));
     }
     dest[x]=(byte)Math.Min(255,Math.Max(0,color));
    }
   }
  });
 }
 static void Main(string[] args){
   kind=args[0];pov=kind=="pov";portrait=kind=="finish"||kind=="blinded"||kind=="identity";
   pop=int.Parse(args[1]);
   bool basic=args.Length>3 && args[3]=="--base";
   baseCamera=basic && !pov;
   int nextArg=basic?4:3, shutter=270;
   if(args.Length>nextArg && args[nextArg].StartsWith("--shutter="))
     shutter=int.Parse(args[nextArg++].Substring(10),CultureInfo.InvariantCulture);
   if(shutter<180 || shutter>360)throw new Exception("shutter");
   double pad=(360-shutter)/720.0;
   beats=args.Skip(nextArg).Select(x=>int.Parse(x)).ToArray();
   double[] edge=File.ReadAllLines(args[2]).Select(s=>double.Parse(s,CultureInfo.InvariantCulture)).ToArray();
   if(edge.Length<2 || edge[0]!=0)throw new Exception("Missing clock");
   for(int j=1;j<edge.Length;j++)if(!(edge[j]-edge[j-1]>=.99999 && edge[j]-edge[j-1]<14))throw new Exception("Frame interval");
   frames=edge.Length-1;Grade();
   Stream input=Console.OpenStandardInput(),output=Console.OpenStandardOutput();
   int read=-1;
   for(int n=0;n<frames;n++){
     double w=edge[n+1]-edge[n],a=edge[n]+pad*w,b=edge[n+1]-pad*w;
     int first=(int)Math.Floor(a),last=(int)Math.Ceiling(b)-1;
     if(last-first>=Slots)throw new Exception("interval");
     while(read<last){
       byte[] frame=ring[++read%Slots];
       for(int pos=0;pos<Size;){int k=input.Read(frame,pos,Size-pos);if(k==0)throw new EndOfStreamException();pos+=k;}
     }
     int sum=0;
     for(int j=first;j<=last;j++){
       int next=(int)Math.Round(256*(Math.Min(j+1,b)-a)/(b-a));
       wt[j-first]=next-sum;sum=next;
     }
     Integrate(first,last-first+1);Finish(n);output.Write(dst,0,Size);
   }
   input.CopyTo(Stream.Null);output.Flush();
   File.WriteAllText(args[2]+".sample",String.Format(CultureInfo.InvariantCulture,
       "{0} {1} {2}",frames,shutter,read+1));
 }
}
