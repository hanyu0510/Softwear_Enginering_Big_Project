"""Drawing in a 720 x 1280 portrait coordinate system."""
from functools import lru_cache
from math import cos, sin, tau

import skia

INK = "102356"
BLUE = "214BEA"
WHITE = "FFFCF1"
LIME = "E1FF64"
PINK = "FFADC6"
SKY = "99E8FF"
ORANGE = "FF6844"


def clamp(t):
    return max(0, min(1, t))


def ease(t):
    x = clamp(t)
    return x*x*(3-2*x)


def pop(t):
    x = clamp(t) - 1
    return 1 + 2.4*x**3 + 1.4*x**2


def mix(a, b, t):
    return a + (b-a)*t


@lru_cache(maxsize=512)
def paint(color, stroke=0):
    p = skia.Paint(Color=0xff000000 | int(color, 16), AntiAlias=True)
    if stroke:
        p.setStyle(skia.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(skia.Paint.kRound_Cap)
        p.setStrokeJoin(skia.Paint.kRound_Join)
    return p


@lru_cache(maxsize=4)
def face(kind):
    manager = skia.FontMgr.RefDefault()
    names = {
        "wide": ["Arial Black", "Arial", "DejaVu Sans"],
        "number": ["Impact", "DejaVu Sans"],
        "cn": ["Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "WenQuanYi Zen Hei"],
        "en": ["Arial", "Liberation Sans", "DejaVu Sans"],
    }
    for name in names[kind]:
        font = manager.matchFamilyStyle(name, skia.FontStyle.Bold())
        if font:
            return font
    raise RuntimeError(f"缺少字体，请安装 {names[kind][0]} 或 {names[kind][-1]}")


class Stage:
    def __init__(self, width, images):
        self.surface = skia.Surface(width, width * 16 // 9)
        self.pixels = skia.Pixmap()
        if not self.surface.peekPixels(self.pixels) or self.pixels.rowBytes() != width*4:
            raise RuntimeError("无法读取画面像素")
        self.pixel_format = {
            skia.ColorType.kBGRA_8888_ColorType: "bgra",
            skia.ColorType.kRGBA_8888_ColorType: "rgba",
        }[self.pixels.colorType()]
        self.c = self.surface.getCanvas()
        self.c.scale(width/720, width/720)
        self.images = images
        self.sample = skia.SamplingOptions(skia.FilterMode.kLinear)

    def push(self, x, y, a=0, s=1):
        self.c.save()
        self.c.translate(x, y)
        self.c.rotate(a)
        self.c.scale(s, s)

    def end(self):
        self.c.restore()

    def box(self, x, y, w, h, color, r=0, line=0):
        rect = skia.Rect.MakeXYWH(x-w/2, y-h/2, w, h)
        self.c.drawRoundRect(rect, r, r, paint(color, line))

    def circle(self, x, y, r, color, line=0):
        if r > 0:
            self.c.drawCircle(x, y, r, paint(color, line))

    def line(self, x, y, xx, yy, color, w=2):
        self.c.drawLine(x, y, xx, yy, paint(color, w))

    def label(self, text, x, y, size, color, kind="cn", limit=680, stroke=0):
        font = skia.Font(face(kind), size)
        font.setSubpixel(True)
        font.setHinting(skia.FontHinting.kNone)
        width = font.measureText(text)
        if width > limit:
            font.setSize(size*limit/width)
            width = font.measureText(text)
        self.c.drawString(text, x-width/2, y+font.getSize()*(.395 if kind=="number" else .355),
                          font, paint(color, stroke))

    def sparkle(self, x, y, r, color, angle=0):
        self.push(x, y, angle, r)
        path = skia.Path()
        path.moveTo(0, -1)
        for px, py in [(1, 0), (0, 1), (-1, 0), (0, -1)]:
            path.quadTo(0, 0, px, py)
        path.close()
        self.c.drawPath(path, paint(color))
        self.end()

    def flower(self, x, y, r, color, angle=0, n=10):
        self.push(x, y, angle)
        for i in range(n):
            self.box(0, -r*.49, r*.43, r, color, r*.22)
            self.c.rotate(360/n)
        self.end()

    def pic(self, i, x, y, w, h, angle=0):
        if i is None or min(w, h) <= 1:
            return
        img = self.images[i]
        s = min(w/img.width(), h/img.height())
        self.push(x, y, angle)
        self.c.drawImageRect(img, skia.Rect.MakeXYWH(-s*img.width()/2, -s*img.height()/2,
                                                     s*img.width(), s*img.height()), self.sample)
        self.end()

    def dust(self, t, color, n=13):
        for j in range(n):
            a = j*2.4
            self.sparkle(360+(280+44*sin(j))*cos(a+t*.16), 640+550*sin(a+t*.16),
                         12+10*cos(t*4+j), color, 8*sin(t+j))

    def brand(self, t, color):
        self.flower(55, 62, 21, color, 30*t, 8)
        self.label("YIDA", 134, 62, 33, color, "wide")
        for j in range(14):
            h = 5+(26+9*sin(t*3))*abs(sin(t*6+j*.72)*cos(j*.15+t))
            self.box(534+j*10, 62, 5, h, color, 3)

    def orbit(self, x, y, rx, ry, a, t, color):
        self.push(x, y, a)
        self.box(0, 0, 2*rx, 2*ry, color, max(rx, ry), 2)
        self.circle(rx*cos(t*tau), ry*sin(t*tau), 8, color)
        self.end()
