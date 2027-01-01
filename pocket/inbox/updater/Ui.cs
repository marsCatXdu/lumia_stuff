using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

namespace PocketInboxUpdater
{
    internal static class Ui
    {
        internal static Color ColorOf(string value) { return ColorTranslator.FromHtml(value); }
        internal static readonly Color Base = ColorOf("#10191D"), Card = ColorOf("#19262C"), Ink = ColorOf("#F5F9FA"),
            Muted = ColorOf("#ACBDC4"), Line = ColorOf("#304047"), Accent = ColorOf("#82E6C7"),
            Deep = ColorOf("#0D2A26"), Alert = ColorOf("#FFBE86"), Problem = ColorOf("#FFAA9F");
        internal static readonly bool IsWindows = Environment.OSVersion.Platform == PlatformID.Win32NT;
        internal static Font Type(float size, bool strong)
        {
            if (IsWindows) return new Font(strong ? "Segoe UI Semibold" : "Segoe UI", size, FontStyle.Regular, GraphicsUnit.Pixel);
            return new Font("Inter", size, strong ? FontStyle.Bold : FontStyle.Regular, GraphicsUnit.Pixel);
        }

        internal static GraphicsPath Rounded(RectangleF r, float radius)
        {
            float d = 2 * radius;
            var path = new GraphicsPath();
            path.AddArc(r.Left, r.Top, d, d, 180, 90);
            path.AddArc(r.Right-d, r.Top, d, d, 270, 90);
            path.AddArc(r.Right-d, r.Bottom-d, d, d, 0, 90);
            path.AddArc(r.Left, r.Bottom-d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }

        internal static void Box(Graphics g, RectangleF r, float radius, Color fill, Color border)
        {
            using (var p = Rounded(r, radius))
            using (var b = new SolidBrush(fill))
            using (var pen = new Pen(border, 1)) {
                g.FillPath(b, p);
                if (border.A > 0) g.DrawPath(pen, p);
            }
        }

        internal static void TextAt(Graphics g, string text, RectangleF r, float size, Color color, bool strong, bool centered)
        {
            using (Font font = Type(size,strong))
            using (var ink = new SolidBrush(color))
            using (var format = new StringFormat()) {
                format.FormatFlags = StringFormatFlags.NoWrap;
                format.Trimming = StringTrimming.EllipsisCharacter;
                format.LineAlignment = StringAlignment.Center;
                if (centered) format.Alignment = StringAlignment.Center;
                g.DrawString(text ?? "",font,ink,r,format);
            }
        }

        internal static void Logo(Graphics g, float x, float y, float width)
        {
            var s = g.Save();
            g.TranslateTransform(x,y);
            g.ScaleTransform(width / 56f, width / 56f);
            Box(g, new RectangleF(0,0,56,56),12,ColorOf("#086958"),Color.Transparent);
            using (var white = new Pen(Color.White, 2.35f)) {
                white.LineJoin = LineJoin.Round;
                white.StartCap = white.EndCap = LineCap.Round;
                using (var shape = Rounded(new RectangleF(11.5f,17.5f,33,22),2)) g.DrawPath(white, shape);
                g.DrawLines(white,new[]{new PointF(13,19),new PointF(28,30),new PointF(43,19)});
            }
            using(var b = new SolidBrush(ColorOf("#086958"))) g.FillEllipse(b,34,8,18,18);
            using(var b = new SolidBrush(Accent)) g.FillEllipse(b,37,11,12,12);
            g.Restore(s);
        }

        internal static void Tick(Graphics g, int x, int y, bool ok)
        {
            using (var circle = new SolidBrush(ok ? ColorOf("#173B34") : ColorOf("#483327")))
            using (var line = new Pen(ok ? Accent : Alert, 1.8f)) {
                line.StartCap = line.EndCap = LineCap.Round;
                g.FillEllipse(circle,x,y,22,22);
                if (ok) g.DrawLines(line,new [] {new Point(x+6,y+11),new Point(x+10,y+15),new Point(x+16,y+8)});
                else {g.DrawLine(line,x+11,y+6,x+11,y+12); g.DrawLine(line,x+11,y+16,x+11,y+16.3f);}
            }
        }

        internal static void FileSymbol(Graphics g, int x, int y)
        {
            var saved = g.Save();
            g.TranslateTransform(x,y);
            var points = new [] {new Point(0,0),new Point(20,0),new Point(31,11),
                new Point(31,41),new Point(0,41)};
            using (var pen = new Pen(Accent,1.7f))
            using (var brush = new SolidBrush(ColorOf("#1C3B37"))) {
                pen.LineJoin = LineJoin.Round;
                g.FillPolygon(brush,points);
                g.DrawPolygon(pen,points);
                g.DrawLines(pen,new [] {new Point(20,0),new Point(20,11),new Point(31,11)});
            }
            Box(g,new RectangleF(-4,19,39,16),3,Accent,Color.Transparent);
            TextAt(g,"APPX",new RectangleF(-4,18,39,18),10,Deep,true,true);
            g.Restore(saved);
        }
    }

    internal sealed class ActionButton : Button
    {
        internal enum Style { Main, Light, Link }
        readonly Style style;
        readonly float scale;
        bool hover, pressed;
        public ActionButton(string text, Style kind, float dpi, Color bg)
        {
            style=kind; scale=dpi;
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
            FlatStyle=FlatStyle.Flat; FlatAppearance.BorderSize=0;
            Text=text; BackColor=bg; Cursor=Cursors.Hand; TabStop=true;
            ForeColor=Ui.Ink;
        }
        protected override void OnMouseEnter(EventArgs e){hover=true;Invalidate();base.OnMouseEnter(e);}
        protected override void OnMouseLeave(EventArgs e){hover=pressed=false;Invalidate();base.OnMouseLeave(e);}
        protected override void OnMouseDown(MouseEventArgs e){pressed=true;Invalidate();base.OnMouseDown(e);}
        protected override void OnMouseUp(MouseEventArgs e){pressed=false;Invalidate();base.OnMouseUp(e);}
        protected override void OnGotFocus(EventArgs e){base.OnGotFocus(e);Invalidate();}
        protected override void OnLostFocus(EventArgs e){base.OnLostFocus(e);Invalidate();}
        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g=e.Graphics;
            g.Clear(BackColor);
            g.SmoothingMode=SmoothingMode.AntiAlias;
            g.ScaleTransform(scale,scale);
            float w=Width/scale,h=Height/scale;
            bool primary=style==Style.Main;
            Color bg = primary ? (Enabled ? (pressed ? Ui.ColorOf("#59C4A4") : hover ? Ui.ColorOf("#9FF2D8") : Ui.Accent) : Ui.ColorOf("#283A40"))
                : style==Style.Light ? (hover ? Ui.ColorOf("#3B515A") : Ui.ColorOf("#2B3E47")) :
                (hover ? Ui.Card : BackColor);
            Color fg = !Enabled ? Ui.Muted : primary ? Ui.Deep : style==Style.Light ? Ui.Ink : Ui.Accent;
            Ui.Box(g,new RectangleF(1,1,w-2,h-2),7,bg,Color.Transparent);
            Ui.TextAt(g,Text,new RectangleF(0,0,w,h),primary ? 17 : 14,fg,true,true);
            if (Focused && ShowFocusCues)
                using (var p = Ui.Rounded(new RectangleF(3,3,w-6,h-6),5))
                using (var pen = new Pen(fg)) {pen.DashStyle=DashStyle.Dot;g.DrawPath(pen,p);}
        }
    }

    internal sealed class OpenCheck : CheckBox
    {
        readonly float scale;
        internal OpenCheck(float dpi) {
            scale=dpi;Text="Open the app after updating"; Cursor=Cursors.Hand;
            SetStyle(ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer, true);
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g=e.Graphics;
            g.Clear(BackColor);
            g.SmoothingMode=SmoothingMode.AntiAlias;
            g.ScaleTransform(scale,scale);
            Color col=Enabled ? Ui.Accent : Ui.Muted;
            Ui.Box(g, new RectangleF(2,7,18,18),4,Checked ? col : Ui.Base,Checked ? col : Ui.Muted);
            if (Checked)
                using (var pen=new Pen(Ui.Deep,2.1f)) g.DrawLines(pen,new []{new Point(6,16),new Point(10,20),new Point(16,12)});
            Ui.TextAt(g,Text,new RectangleF(30,0,270,32),15,Enabled ? Ui.Ink : Ui.Muted,false,false);
            if (Focused && ShowFocusCues) using (var pen=new Pen(Ui.Accent)) g.DrawRectangle(pen,0,1,268,30);
        }
    }
}
