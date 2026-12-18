using System;
using System.IO;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
class Card {
 const int W=640,H=272;
 static Color green=Color.FromArgb(98,255,36);
 static string id;
 static bool silver;
 static double[] phases;
 static double clock(double t){
   if(phases==null)return t;
   double[] src={.04,.35,.67,1.22,4.62,4.98};
   double f=sat(t/4.99),a=0;
   for(int i=0;i<5;i++){
     double b=i==4?1:phases[i];
     if(f<=b)return src[i]+(src[i+1]-src[i])*(f-a)/(b-a);
     a=b;
   }
   return 4.98;
 }
 static Image logo;
 static double sat(double x){return Math.Max(0,Math.Min(1,x));}
 static double ease(double x){return 1-Math.Pow(1-sat(x),3);}
 static Color C(double a, Color c){return Color.FromArgb((int)(255*sat(a)),c);}
 static void line(Graphics g,Color c,float w,float x,float y,float u,float v){using(Pen p=new Pen(c,w))g.DrawLine(p,x,y,u,v);}
 static void rect(Graphics g,Color c,float x,float y,float w,float h){using(var b=new SolidBrush(c))g.FillRectangle(b,x,y,w,h);}
 static void flare(Graphics g,float x,float y,float r,float h,double a){
 using(var path=new GraphicsPath()){path.AddEllipse(x-r,y-h,2*r,2*h);using(var b=new PathGradientBrush(path)){b.CenterColor=C(a,green);b.SurroundColors=new Color[]{C(0,green)};g.FillPath(b,path);}}}
 static GraphicsPath word(string s){
 bool wide=System.Text.RegularExpressions.Regex.IsMatch(s,@"[\u3000-\u9fff\uf900-\ufaff]");
 var p=new GraphicsPath();
 using(var f=new FontFamily(wide?"Microsoft YaHei":"Arial Black"))
 p.AddString(s,f,wide?(int)FontStyle.Bold:0,58,new PointF(0,0),StringFormat.GenericTypographic);
 if(p.PointCount==0)throw new ArgumentException("Card text has no visible glyphs");
 var b=p.GetBounds();float w=Math.Min(silver?252:254,b.Width*1.04f),h=Math.Min(silver?37:36,w*b.Height/b.Width);
 using(var m=new Matrix(w/b.Width,0,0,h/b.Height,(silver?255:246)-(b.X+b.Width/2)*w/b.Width,144-(b.Y+b.Height/2)*h/b.Height))p.Transform(m);return p;}
 static void paint(Graphics g,double t,GraphicsPath name){
 g.Clear(Color.Transparent);g.ResetTransform();g.ScaleTransform(2,2);g.SmoothingMode=SmoothingMode.AntiAlias;
 if(t<.04||t>=4.98)return;
 float exit=(float)sat((t-4.62)/.36);
 g.TranslateTransform(0,265*exit*exit*exit-4*(float)Math.Sin(exit*Math.PI));
 var original=g.Save();g.TranslateTransform(98,0);float open=(float)ease((t-.35)/.65),l=42,r=l+398*open,hh=45*(float)ease((t-.32)/.36),y=145;
 double flash=Math.Exp(-Math.Pow((t-.23)/.09,2)),shimmer=.5+.5*Math.Sin(t*4);
 var rng=new Random((int)(t*26)+421);
 if(open>.055){
 float a=Math.Min(hh,(r-l)*.15f);
 PointF[] q={new PointF(l,y),new PointF(l+a,y-hh),new PointF(r-a,y-hh),new PointF(r,y),new PointF(r-a,y+hh),new PointF(l+a,y+hh)};
 using(var shape=new GraphicsPath()){
 shape.AddPolygon(q);
 for(int j=14;j>=2;j-=2)using(var pen=new Pen(C((silver?.010:.022)+(silver?.026:.034)*flash,green),j))g.DrawPath(pen,shape);
 using(var b=new LinearGradientBrush(new Point(0,100),new Point(0,190),(silver?Color.FromArgb(244,17,18,22):Color.FromArgb(241,14,21,16)),(silver?Color.FromArgb(246,8,8,11):Color.FromArgb(247,4,6,8))))g.FillPath(b,shape);
 g.SetClip(shape);
 float sw=(float)((t*148+102)%600)-60;
 for(int i=0;i<320;i++){
 float x=42+(i*177%398),v=102+(i*73%87);
 double s=Math.Exp(-Math.Pow((x-sw)/45,2));
 rect(g,C(.008+(s*.09)+.015*Math.Sin(t*5+i),green),x,v,1+i%7,.65f);}
 for(int i=0;i<32;i++){
 float x=rng.Next(55,425),v=rng.Next(103,188);
 if(v>121&&v<167&&x>100&&x<380)continue;
 rect(g,C(rng.NextDouble()*(.12+flash*.7),green),x,v,rng.Next(1,18),rng.Next(1,4));
 if(i%6==0)line(g,C(.48,green),.8f,x,v,x+6,v);}
  var texture=new Random(87);
 for(int cluster=0;cluster<18;cluster++){
 float cx=83+texture.Next(310),cy=cluster%2==0?109+texture.Next(10):171+texture.Next(11);
 double pulse=.1+.55*Math.Pow(.5+.5*Math.Sin(6*t+cluster*17),4);
 for(int piece=0;piece<19;piece++){
 float dx=texture.Next(-16,17),dy=texture.Next(-4,5);
 rect(g,C(pulse*texture.NextDouble(),green),cx+dx,cy+dy,1+texture.Next(6),piece%5==0?2:1);}
 }
 flare(g,sw,102,56,9,.23);flare(g,r-22,y,52,46,.18+flash*.7);
 g.ResetClip();
 using(var pen=new Pen(C((silver?.64:.73)+shimmer*.13,green),silver?1.03f:1.25f))g.DrawPath(pen,shape);
 for(int k=1;k<2;k++){
 float edge=k==0?l:r,d=k==0?1:-1;
 for(int j=0;j<2;j++){
 float xx=edge+d*(8+j*6)*Math.Min(1,open*4),h=a*(j==0?.87f:.37f);
 for(int z=-1;z<=1;z+=2)line(g,C(j==0?.99:.55,green),j==0?1.55f:1,xx,y,xx+d*h,y+z*h);}
 }
 if(open>.92){
 for(int z=-1;z<=1;z+=2){
 float v=y+z*hh;
 line(g,C(.94,green),2,114,v,145,v);
 line(g,C(.95,green),2,337,v,368,v);
 flare(g,sw,v,40,3,.8*sat((sw-90)/20)*sat((390-sw)/20));}
 }
 }}
 if(t>.67){
 double glitch=1-sat((t-.67)/.55);
 double fade=ease((t-.67)/.27);
 string temp=id;
 if(glitch>.14){char[] cs=id.ToCharArray();for(int i=0;i<cs.Length;i++)if(rng.NextDouble()<glitch)cs[i]="AZ3X9+/#07"[rng.Next(10)];temp=new String(cs);}
 using(var p=word(temp)){
 for(int j=12;j>=2;j-=2)using(var pen=new Pen(C(fade*((silver?.006:.014)+glitch*(silver?.025:.035)),green),j){LineJoin=LineJoin.Round})g.DrawPath(pen,p);
 for(int j=0;j<8;j++){
 var state=g.Save();float shift=(float)(glitch*rng.Next(-28,29));
 g.TranslateTransform(shift,0);
 if(glitch>0)g.SetClip(new RectangleF(75,120+j*6,330,6));
 using(var b=new SolidBrush(C(fade,glitch>.2&&j%3==0?green:(silver?Color.FromArgb(249,251,255):Color.FromArgb(248,255,243)))))g.FillPath(b,p);
 g.Restore(state);if(glitch<=0)break;}
 if(glitch>.1)for(int i=0;i<9;i++)rect(g,C(glitch*.85,green),rng.Next(92,349),rng.Next(124,162),rng.Next(6,46),1);
 }}
 float fx=t<.35?49:r-5;
 if(t>.35&&t<.96){
 double v=sat((t-.04)/.12)*sat((.96-t)/.26);
 flare(g,fx,y,42,23,v);flare(g,fx,y,95,2,v);
 rect(g,C(v,Color.White),fx-2,y-2,4,4);}
 var pr=new Random(84);
 for(int i=0;i<90;i++){
 double age=(t-.33-pr.NextDouble()*.42)*1.9;
 float vx=pr.Next(-50,140),vy=pr.Next(-90,90);
 if(age<0||age>1)continue;
 float x=(float)(45+365*(i%7)/6.0*open+vx*age),v=(float)(145+vy*age);
 line(g,C((1-age)*.8,green),1,x,v,x+3,v-1);}

 g.Restore(original);
 double u=ease((t-.04)/.47);
 float size=(float)(.17+.83*u+.055*Math.Sin(sat((t-.23)/.26)*Math.PI));
 g.TranslateTransform(126,145-(float)(68*(1-u)));
 g.RotateTransform((float)(-146*(1-u)));
 g.ScaleTransform(size,size);
 var diamond=new PointF[]{new PointF(0,-84),new PointF(84,0),new PointF(0,84),new PointF(-84,0)};
 double burst=Math.Exp(-Math.Pow((t-.4)/.1,2));
 for(int j=14;j>0;j-=2)using(var pen=new Pen(C((silver?.014:.035)+burst*(silver?.03:.04),green),j))g.DrawPolygon(pen,diamond);
 using(var b=new LinearGradientBrush(new Point(0,-84),new Point(0,84),(silver?Color.FromArgb(255,23,25,30):Color.FromArgb(255,16,30,20)),(silver?Color.FromArgb(255,7,8,11):Color.FromArgb(255,3,8,7))))g.FillPolygon(b,diamond);
 using(var pen=new Pen(C(silver?.83:.95,green),silver?1.22f:1.6f))g.DrawPolygon(pen,diamond);
 for(int j=-1;j<=1;j+=2)for(int d=-1;d<=1;d+=2){
 line(g,C(.44,green),1,76*j,0,56*j,20*d);
 line(g,C(.5,green),1,0,76*d,10*j,66*d);}
 flare(g,0,0,58,57,(silver?.058:.14)+(silver?.035:.09)*shimmer+burst*(silver?.6:.7));
 float pop=(float)ease((t-.34)/.31);
 if(pop>0){
 var st=g.Save();
 g.ScaleTransform(pop,pop);
 if(logo!=null){
   float d=(silver?89f:92f)/Math.Max(logo.Width,logo.Height);
   g.DrawImage(logo,-logo.Width*d/2,-logo.Height*d/2,logo.Width*d,logo.Height*d);
 }else{
   using(var glyph=word(System.Globalization.StringInfo.GetNextTextElement(id))){
     var bounds=glyph.GetBounds();
     float k=72/Math.Max(bounds.Width,bounds.Height);
     g.ScaleTransform(k,k);g.TranslateTransform(-bounds.X-bounds.Width/2,-bounds.Y-bounds.Height/2);
     using(var brush=new SolidBrush(green))g.FillPath(brush,glyph);
   }
 }
 g.Restore(st);}
 if(burst>.01){flare(g,0,0,78,9,burst);flare(g,0,0,45,45,burst);}
 }
 static void Main(string[] args){
 silver=args.Length>3 && args[3]=="silver";
 if(args.Length==8){
   phases=new double[4];
   for(int j=0;j<4;j++)phases[j]=double.Parse(args[4+j],System.Globalization.CultureInfo.InvariantCulture);
 }
 id=args[0];if(args.Length>2 && args[2].Length!=0)logo=Image.FromFile(args[2]);
 if(args.Length>1)green=ColorTranslator.FromHtml(args[1]);
 using(var hi=new Bitmap(2*W,2*H,PixelFormat.Format32bppPArgb))
 using(var lo=new Bitmap(W,H,PixelFormat.Format32bppArgb))
 using(var g=Graphics.FromImage(hi))using(var o=Graphics.FromImage(lo))using(var name=word(id)){
 o.InterpolationMode=InterpolationMode.HighQualityBilinear;o.PixelOffsetMode=PixelOffsetMode.Half;o.CompositingMode=CompositingMode.SourceCopy;
 var buf=new byte[W*H*4];var agg=new int[W*H*4];var output=Console.OpenStandardOutput();
 for(int n=0;n<600;n++){
 int count=(phases==null?n>560:n>phases[3]*599)?8:1; if(count>1)Array.Clear(agg,0,agg.Length);for(int k=0;k<count;k++){paint(g,clock((n-k*.09)/120.0),name);o.DrawImage(hi,0,0,W,H);
 var data=lo.LockBits(new Rectangle(0,0,W,H),ImageLockMode.ReadOnly,PixelFormat.Format32bppArgb);
 Marshal.Copy(data.Scan0,buf,0,buf.Length);lo.UnlockBits(data);if(count>1)for(int i=0;i<buf.Length;i+=4){int al=buf[i+3];agg[i+3]+=al;for(int j=i;j<i+3;j++)agg[j]+=buf[j]*al;}}if(count>1)for(int i=0;i<buf.Length;i+=4){int al=agg[i+3];buf[i+3]=(byte)(al/count);if(al>0)for(int j=i;j<i+3;j++)buf[j]=(byte)(agg[j]/al);}output.Write(buf,0,buf.Length);
 }}}
}
