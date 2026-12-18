using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Drawing.Drawing2D;
using System.Runtime.InteropServices;
using System.Collections.Generic;
class Titles{
 const int W=960,H=540;
 static Graphics g;
 static bool learned;
 static Color blue=Color.FromArgb(23,94,255),ice=Color.FromArgb(44,222,255);
 static double Sat(double t){return Math.Max(0,Math.Min(1,t));}
 static double E(double t){return 1-Math.Pow(1-Sat(t),3);}
 static double Bell(double t){return Math.Exp(-t*t);}
 static Color A(Color c,double a){return Color.FromArgb((int)(255*Sat(a)),c);}
 static Dictionary<string,GraphicsPath> cache=new Dictionary<string,GraphicsPath>();
 static GraphicsPath Glyph(string s){
 if(!cache.ContainsKey(s)){
 var p=new GraphicsPath();using(var f=new FontFamily("Arial Black"))p.AddString(s,f,0,180,new PointF(0,0),StringFormat.GenericTypographic);
 var r=p.GetBounds();using(var m=new Matrix(1/r.Width,0,0,1/r.Height,-r.X/r.Width-.5f,-r.Y/r.Height-.5f))p.Transform(m);cache[s]=p;}
 return cache[s];}
 static void T(string s,double x,double y,double w,double h,Color c,double a,double bloom){
 if(a<.005||w<1||h<1)return;
 using(var p=(GraphicsPath)Glyph(s).Clone()){
 using(var m=new Matrix((float)w,0,0,(float)h,(float)x,(float)y))p.Transform(m);
 if(bloom>.01)for(int j=1;j<=5;j++)using(var pen=new Pen(A(c,bloom*a*.044),j*j*1.3f){LineJoin=LineJoin.Round})g.DrawPath(pen,p);
 using(var b=new SolidBrush(A(c,a)))g.FillPath(b,p);}}
 static void light(double x,double y,double w,double h,Color c,double a){
 if(a<.01)return;
 using(var p=new GraphicsPath()){p.AddEllipse((float)(x-w),(float)(y-h),(float)(2*w),(float)(2*h));using(var b=new PathGradientBrush(p)){b.CenterColor=A(c,a);b.SurroundColors=new Color[]{A(c,0)};g.FillPath(b,p);}}}
 static void spark(double t,Color c,int count){
 if(t<0||t>1)return;
 var rand=new Random(41);
 for(int k=0;k<count;k++){
 double angle=rand.NextDouble()*6.28,len=(30+rand.NextDouble()*360)*E(t),dx=Math.Cos(angle),dy=Math.Sin(angle)*.53;
 double x=dx*len,y=dy*len;
 using(var pen=new Pen(A(k%3==0?Color.White:c,(1-t)*.84),1+k%3))g.DrawLine(pen,(float)x,(float)y,(float)(x+dx*(1-t)*12),(float)(y+dy*(1-t)*12));}}
 static void clutch(double t,string n){
 double a=Sat((t-.05)/.055),u=E((t-.07)/.61),m=E((t-1.01)/.32),fly=E((t-1.64)/.24),end=E((t-2.99)/.19);
 if(a==0||end>=1)return;
 double pop=Bell((t-(learned?1.715:1.76))/.105);
 light(0,0,410,218,blue,.21*Bell((t-.45)/.3)+.35*Bell((t-1.48)/.32));
 spark((t-.3)/.82,ice,30);
 if(t<1.35){
 for(int i=0;i<3;i++){
 double start=.065+(.11*(2-i)),q=E((t-start)/.44),fade=Sat((t-start)/.07)*(1-m),z=1+2.35*(1-q);
 double x=(i-1)*(143+90*(1-q))-Math.Sin(q*5)*40*(1-q);
 double y=(1-q)*(i==1?80:-40);
 double jitter=(1-u)*15+Bell((t-.51)/.12)*6;
 string s="ONE".Substring(i,1);
 T(s,x-jitter,y-1,127*z,111*z,ice,fade*.8,1);
 T(s,x+jitter,y+2,127*z,111*z,blue,fade,.85);
 T(s,x+(i-1)*60*m,y,127*z*(1-m*.62),111*z*(1-m*.62),Color.White,fade,.6);
 }}
 double show=E((t-1.13)/.32),zoom=learned?E((t-1.655)/.58):E((t-1.71)/.39);
 if(show>0){
 double h=(434-282*zoom)*(1+.32*end),w=h*(n=="1"?.48:.77),alpha=show*(1-end);
 light(0,0,290,205,ice,.4*pop);
 T(n,0,0,w,h,blue,alpha*(.55+.19*show)*(1-zoom),.5);
 T(n,0,0,w*.68,h*.68,ice,alpha*.6*(1-zoom),.4);
 T(n,0,0,w,h,Color.White,alpha*(learned?Sat((t-1.53)/.15):Sat((t-1.62)/.21)),.14+pop);
 if(learned){
    T(n,-6,4,w,h,ice,alpha*.16*pop,.95);
    light(0,0,190,170,ice,.13*pop);
 }
 }
 double vs=Sat((t-.99)/.15)*(1-fly);
 for(int j=-1;j<2;j+=2){
 double x=j*(55+181*(1-m)+465*fly);
 if(learned && t>1.64){
    for(int k=1;k<=10;k++){
       double r=k/10.0;
       T(j<0?"V":"S",x-j*r*fly*260,0,106+146*fly,103+89*fly,ice,.16*pop*(1-r*.76),.18);
    }
    light(x-j*70,0,225,70,ice,.68*pop);
    vs=1-Sat((t-1.68)/.14);
 }
 light(x,0,80+100*fly,82,ice,pop*.85);
 T(j<0?"V":"S",x,0,106+166*fly,103+92*fly,Color.White,vs,1);}
 light(0,0,395,4,ice,Bell((t-1.13)/.065)*.93);
 spark((t-1.72)/.62,ice,24);
 }
 static void kill(double t,string n){
 double a=Sat((t-.045)/.065),q=E((t-.05)/.38),r=E((t-.14)/.38),end=E((t-1.7)/.27),hit=Bell((t-.34)/.086);
 if(a==0||end>=1)return;
 double opacity=a*(1-end),size=1+.05*Math.Sin(9*t)*Math.Exp(-t*3)-.055*t;
 light(0,0,330,190,blue,opacity*(.22+hit*.36));
 spark((t-.28)/.96,ice,46);
 for(int j=-1;j<=1;j+=2){
 double k=j<0?q:r;
 double x=j*(86*size+299*(1-k)+210*end);
 double y=(1-k)*43*j;
 double w=(j<0?148:164)*size+140*(1-k),h=177*size+146*(1-k);
 string s=j<0?n:"K";
 double v=opacity*(j<0?1:Sat((t-.14)/.055));
 for(int z=4;z>=1;z--)T(s,x+j*z*11*(1-k),y,w,h,blue,v*.1*(1-k),0);
 if(j>0)T(s,x,y+2,w,h,blue,v,.46+hit);
 T(s,x,y+2,w,h,j<0?Color.White:ice,v*(j<0?1:.48+hit*.44),.46+hit);
 }
 for(int j=-1;j<2;j+=2){
 float x=(float)(j*(193-21*t)),y=(float)(107*size*j);
 using(var pen=new Pen(A(ice,opacity*.82),2))g.DrawLine(pen,x,y,x-(float)(j*92*r),y);
 light(x*(1-2*hit),y,48,4,ice,opacity);}
 light(0,0,415,6,Color.White,.75*hit);
 }
 static void Main(string[] args){
 bool isKill=args[0]=="K";int frames=isKill?240:384;
 double[] beat={0,.99,1.64,2.99,3.2};
 double[] at={0,0,0,0,1};
 learned=!isKill && args.Length==5;
 if(learned)for(int j=1;j<=3;j++)
   at[j]=double.Parse(args[j+1],System.Globalization.CultureInfo.InvariantCulture);
 var stream=Console.OpenStandardOutput();var raw=new byte[W*H*4];
 using(var bmp=new Bitmap(W,H,PixelFormat.Format32bppArgb))using(g=Graphics.FromImage(bmp)){
 g.SmoothingMode=SmoothingMode.AntiAlias;g.PixelOffsetMode=PixelOffsetMode.HighQuality;
 for(int frame=0;frame<frames;frame++){
 g.ResetTransform();g.Clear(Color.Transparent);g.TranslateTransform(W/2,H/2);
 double t=frame/120.0;
 if(!isKill && args.Length==5){
   double f=frame/383.0;
   int j=1;while(j<4 && f>at[j])j++;
   t=beat[j-1]+(beat[j]-beat[j-1])*(f-at[j-1])/(at[j]-at[j-1]);
 }
 if(isKill)kill(t,args[1]);else clutch(t,args[1]);
 var d=bmp.LockBits(new Rectangle(0,0,W,H),ImageLockMode.ReadOnly,PixelFormat.Format32bppArgb);
 Marshal.Copy(d.Scan0,raw,0,raw.Length);bmp.UnlockBits(d);stream.Write(raw,0,raw.Length);
 }}}
}
