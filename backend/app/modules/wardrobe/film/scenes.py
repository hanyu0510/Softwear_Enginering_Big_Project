import skia
from math import cos, sin, tau

from .drawing import BLUE, INK, LIME, ORANGE, PINK, SKY, WHITE, Stage, paint, ease, mix, pop

PAPER = "FFF6E0"
SWATCHES = [
    ("白", "F0E5CD"), ("黑", "262942"), ("灰", "9BA7B7"), ("蓝", "4772AC"),
    ("绿", "389974"), ("红", "9C284A"), ("粉", "FA91BA"), ("黄", "FFCE35"),
    ("卡其", "D8AF73"), ("棕", "985835"), ("紫", "A181E6"), ("橙", "FF8638"),
    ("cream", "F0E5CD"), ("black", "262942"), ("blue", "4772AC"),
]
SEASON_ART = [
    ("春", "SPRING", "FBB5D9", "A01860", "FFF490"),
    ("夏", "SUMMER", "91E6FF", "0A50C9", "FFEF6A"),
    ("秋", "AUTUMN", "FFC773", "892F26", "F06631"),
    ("冬", "WINTER", "243FCB", "F6FAFF", "95E8FF"),
]


def swatch(name):
    return next((rgb for token, rgb in SWATCHES if token in name.lower()), "B1A3F0")


class Film(Stage):
    def __init__(self, width, story, images):
        super().__init__(width, images)
        self.story = story
        self.pieces = story.items
        self.ids = story.gallery
        self.colors = story.colors
        self.main = next(iter(self.colors.most_common(1)), ("", 0))
        self.color_ids = [i for i in reversed(images) if i >= 0 and self.pieces[i].color == self.main[0]]
        self.kinds = story.kinds
        # Each segment starts on a beat. Legacy jobs have no yearly aggregates.
        self.timeline = [(3, self.cabinet, BLUE)]
        if story.review:
            self.timeline.append((6, self.calendar, PAPER))
        self.timeline.append((6.5, self.collection, PAPER))
        if story.wall:
            self.timeline.extend([(5, self.breakdown, LIME), (7, self.album, BLUE)])
        self.timeline.extend([(3.5, self.palette, INK), (8, self.season, SEASON_ART[0][2]),
                              (3, self.spotlight, PINK)])
        if story.review:
            self.timeline.append((4, self.receipt, SKY))
        self.timeline.append((2, lambda s: self.cabinet(s, True), BLUE))
        self.duration = int(sum(segment[0] for segment in self.timeline))

    def frame(self, t):
        for index, (length, draw, _) in enumerate(self.timeline):
            if t >= length:
                t -= length
                continue
            draw(t)
            if t > length-.4 and index+1 < len(self.timeline):
                u = (t-length+.4)/.4
                self.circle(360, 640, 800*ease(u*1.18), ORANGE if index%2 else LIME)
                self.circle(360, 640, 800*ease((u-.17)*1.24), self.timeline[index+1][2])
            break
        return self.pixels.addr()

    def calendar(self, t):
        review = self.story.review
        peak = max(review.months)
        month = review.months.index(peak)+1
        self.box(360, 640, 730, 1290, PAPER)
        self.brand(t, INK)
        self.push(360, 245, -3, pop(t/.48))
        self.label(f"{review.year} 年入橱记录", 0, -43, 62, INK)
        self.label(f"有 {sum(review.months)} 件是在这一年加入的", 0, 48, 37, BLUE)
        self.end()
        self.box(368, 675, 614, 590, INK, 36)
        self.box(360, 665, 614, 590, WHITE, 36)
        self.box(360, 665, 614, 590, INK, 36, 5)
        for x in (140, 580):
            self.box(x, 371, 26, 70, ORANGE, 13)
            self.box(x, 371, 26, 70, INK, 13, 4)
        for j, count in enumerate(review.months):
            x = 107 + j*46
            k = ease((t-.38-j*.067)/.83)
            h = max(9, 310*count/peak)*k
            self.box(x, 826-h/2, 32, h, ORANGE if count == peak else BLUE if count else "DBE3FA", 14)
            self.label(str(j+1), x, 869, 26, INK, "number")
        self.label("入橱月份", 360, 925, 25, INK)
        self.push(360, 1087, 0, pop((t-1.52)/.53))
        self.box(0, 0, 604, 102, BLUE, 51)
        line = f"{month} 月添得最多，共 {peak} 件"
        if review.months.count(peak) > 1:
            line = f"有 {review.months.count(peak)} 个月并列第一，各 {peak} 件"
        self.label(line, 0, -3, 36, WHITE, limit=555)
        self.end()
        self.sparkle(623, 461, 36, ORANGE, 24*t)
        self.label("只统计目前还在衣橱里的已确认衣物", 360, 1200, 26, INK)

    def receipt(self, t):
        review = self.story.review
        self.box(360, 640, 730, 1290, SKY)
        self.brand(t, INK)
        self.dust(t, WHITE)
        self.push(360, 646+1100*(1-pop(t/.65)), -3+sin(t*2))
        self.box(10, 14, 573, 861, BLUE, 14)
        self.box(0, 0, 573, 861, WHITE, 14)
        for i in range(15):
            for edge in (-430, 430):
                self.circle(38*i-266, edge, 10, SKY)
        self.label(f"{review.year}   /   YIDA", 0, -335, 34, BLUE, "wide")
        self.label("我的衣橱小票", 0, -240, 58, INK)
        for j in range(25):
            self.line(-244+20*j, -168, -234+20*j, -168, INK, 3)
        entries = [("目前在衣橱里", self.story.total, "件"),
                   ("其中已收藏", review.favorites, "件"),
                   (f"{review.year} 年保存的穿搭", review.outfits, "套")]
        for j, (name, count, unit) in enumerate(entries):
            y = -75+116*j
            self.label(name, -94, y, 34, INK, limit=295)
            self.label(f"{count} {unit}", 160, y, 39, BLUE, limit=155)
        for j in range(65):
            self.box(-224+7*j, 300, 2+j*j%5, 72, INK)
        self.end()
        self.flower(598, 234, 77*pop((t-.64)/.48), LIME, 20*t)
        self.label("留一张，明年再来看看", 360, 1188, 38, INK)

    def cabinet(self, t, ending=False):
        self.box(360, 640, 730, 1290, BLUE)
        self.circle(360, 714, 455, "2857FA")
        self.orbit(360, 675, 490, 270, -26, t*.12, "7AAAFF")
        self.orbit(360, 675, 490, 270, 26, .4+t*.12, "7AAAFF")
        for j in range(-7, 8):
            self.line(360+65*j, 1040, 360+160*j, 1300, "537DFF", 2)
        for y in (1040, 1070, 1110, 1166, 1244):
            self.line(0, y, 720, y, "537DFF")
        self.brand(t, WHITE)
        self.dust(t, LIME, 10)
        u = ease((t-2.14)/.78) if not ending else 0
        self.push(360, 655, -5*u, (1+3.7*u**3)*(.9+.1*pop(t*2)))
        self.label("衣橱映记", 0, -444, 121, INK, stroke=6)
        self.label("衣橱映记", 0, -451, 121, WHITE, stroke=4)
        self.label("衣橱映记", 0, -451, 121, WHITE)
        if self.story.review:
            self.label(f"{self.story.review.year} 年度回顾", 0, -349, 31, LIME)
        else:
            self.label("M Y    W A R D R O B E", 0, -342, 21, LIME, "en")
        self.box(0, 411, 510, 34, INK, 20)
        for side in (-1, 1):
            self.box(side*183, 369, 39, 70, ORANGE, 12)
            self.box(side*183, 369, 39, 70, INK, 12, 6)
        self.box(8, 42, 472, 638, INK, 40)
        self.box(0, 31, 472, 638, WHITE, 40)
        self.box(0, 31, 472, 638, INK, 40, 8)
        self.box(0, 31, 428, 596, INK, 25)
        self.line(-205, -175, 205, -175, LIME, 7)
        for j, i in enumerate(self.ids[:3]):
            self.pic(i, (j-(min(len(self.ids), 3)-1)/2)*107, 23, 195, 350, -10+9*j)
        for side in (-1, 1):
            self.push(212*side, 30)
            self.c.scale(side*(1-1.76*u), 1+.16*u)
            self.box(-106, 0, 212, 594, "80D9FF", 19)
            self.box(-106, 0, 212, 594, INK, 19, 6)
            self.box(-106, -4, 174, 550, SKY, 88)
            self.box(-106, -4, 174, 550, WHITE, 88, 3)
            for n in range(3):
                self.box(-106, -184+n*20, 88, 8, BLUE, 5)
            self.circle(-171, 12, 22, INK)
            self.circle(-171, 6, 20, LIME)
            self.circle(-171, 6, 20, INK, 4)
            self.end()
        self.sparkle(-230, -224, 60, LIME, 10+t*15)
        self.sparkle(235, 261, 47, WHITE, -15-t*22)
        # Swinging paper shop tag attached to the left knob.
        self.push(-41-355*u, 36, -18+12*sin(t*4))
        self.line(0, 0, 0, 78, INK, 4)
        self.box(4, 143, 109, 151, INK, 14)
        self.box(0, 138, 109, 151, ORANGE, 14)
        self.box(0, 138, 109, 151, INK, 14, 5)
        self.circle(0, 80, 7, INK)
        self.label(f"{self.story.total:02}", 0, 130, 66, WHITE, "number", 92)
        self.label("PIECES", 0, 186, 16, WHITE, "en")
        self.end()
        self.end()
        self.box(360, 1166+240*u, 380, 78, LIME, 40)
        self.label("这就是我的衣橱" if ending else "打开我的衣橱", 360, 1164+240*u, 34, INK)

    def collection(self, t):
        self.box(360, 640, 730, 1290, PAPER)
        n = len(self.ids)
        k = ease((t-2.95)/.82)
        intro = pop(t/.6)
        self.brand(t, BLUE)
        if k < 1:
            self.push(360, 640, -25*k, max(.001, (1-k)*intro))
            self.circle(0, 0, 319, "EFDFBD", 2)
            self.circle(0, 0, 276, BLUE, 2)
            self.circle(0, 0, 205, LIME)
            self.label(f"{self.story.total:02d}", 0, -34, 266, BLUE, "number", 330)
            self.label("件衣物", 0, 118, 39, INK)
            self.end()
            self.label("我的衣橱里有", 360, 175-330*k, 54, INK)
            self.label("T H E    C O L L E C T I O N", 360, 1132+300*k, 20, BLUE, "en")
        if k > 0:
            self.label(f"一共 {self.kinds} 个类别", 360, -120+312*k, 66, INK)
            self.label("按类别排排站" if self.story.total <= n else f"从衣橱里挑出的 {n} 件", 360, 1360-203*k, 32, BLUE)
        for j, i in enumerate(self.ids):
            a = tau*(j/n-.25)+t*.47
            b = pop((t-j*.047)/.48)
            x, y = 360+(256+8*cos(t*4+j))*cos(a), 640+339*sin(a)
            col, row = j%3, j//3
            dx = 360+(col-(min(n-3*row, 3)-1)/2)*220
            dy = 680+(row-(n-1)//3/2)*279
            q = ease((t-2.94-.042*j)/.83)
            self.push(mix(x, dx, q), mix(y, dy, q), mix(15*sin(a+t), 0, q), b)
            if q:
                tile = [SKY, PINK, LIME, "FFD591", "BCACFF"][j%5]
                self.box(0, 0, q*205, q*261, tile, 22)
                if q > .85:
                    self.label(self.pieces[i].category, 0, 95, 26, INK)
            s = 149+36*q+8*sin(t*4+j)
            self.pic(i, 0, -22*q, s, s, 4*sin(t*3+j))
            self.end()
        self.dust(t, ORANGE, 6)

    def breakdown(self, t):
        counts = self.story.categories.most_common()
        leader, peak = counts[0]
        self.box(360, 640, 730, 1290, LIME)
        self.brand(t, INK)
        self.push(360, 201, -3, pop(t/.45))
        self.box(5, 8, 575, 125, INK, 27)
        self.box(0, 0, 575, 125, WHITE, 27)
        self.box(0, 0, 575, 125, INK, 27, 5)
        self.label("衣橱里有什么", 0, -3, 66, INK)
        self.end()
        self.sparkle(88, 269, 43, ORANGE, t*52)
        self.sparkle(630, 155, 39, BLUE, -t*38)
        step = min(144, 720/len(counts))
        for j, (category, count) in enumerate(counts):
            y = 670 + (j-(len(counts)-1)/2)*step
            k = ease((t-.26-j*.09)/.84)
            self.label(category, 110, y, 34, INK, limit=145)
            self.box(383, y, 366, 48, WHITE, 24)
            width = 366*count/peak*k
            if width > 1:
                self.box(200+width/2, y, width, 48, [BLUE, ORANGE, PINK, SKY][j%4], 24)
            self.box(383, y, 366, 48, INK, 24, 3)
            self.label(str(round(k*count)), 629, y-2, 46, INK, "number", 104)
        self.push(360, 1140, 0, pop((t-1.35)/.42))
        self.box(0, 0, 546, 88, INK, 44)
        if len(counts) == 1:
            line = f"这 {peak} 件都是{leader}"
        elif counts[1][1] == peak:
            line = f"数量最多的类别有 {peak} 件"
        else:
            line = f"{leader}最多，占了 {peak/self.story.total:.0%}"
        self.label(line, 0, -2, 37, WHITE, limit=500)
        self.end()

    def album(self, t):
        self.box(360, 640, 730, 1290, BLUE)
        self.brand(t, WHITE)
        self.label("翻翻我的衣橱", 360, 180, 60, WHITE)
        self.sparkle(92, 182, 31, LIME, 42*t)
        self.sparkle(628, 182, 31, PINK, -42*t)
        n = len(self.story.wall)
        pages = (n+11)//12
        # Split evenly so the final page never contains just one photo.
        per_page = (n+pages-1)//pages
        active = min(pages-1, int(t*pages/7))
        for p in range(pages):
            start = p*per_page
            count = min(per_page, n-start)
            columns = 3
            rows = (count+2)//3
            local = t-p*7/pages
            if local < 0 or local > 7/pages+.6:
                continue
            for j in range(count):
                col, row = j%columns, j//columns
                x = 360+(col-(min(3, count-row*3)-1)/2)*212
                y = 674+(row-(rows-1)/2)*211
                progress = local-.048*(row+col)
                # Hinge the card around its vertical axis before revealing the next.
                k = ease((progress-.14)/.32) - ease((progress-7/pages+.14)/.28)
                if k <= .001:
                    continue
                self.push(x, y, 2*sin(j*7+t*.9))
                self.c.scale(k, 1)
                self.box(4, 7, 194, 192, INK, 19)
                self.box(0, 0, 194, 192, "FFFFFF", 19)
                self.pic(-1-start-j, 0, 0, 174, 172)
                self.box(0, 0, 194, 192, INK, 19, 3)
                self.end()
        for p in range(pages):
            self.box(360+(p-(pages-1)/2)*84, 1150, 70, 11, LIME if p == active else SKY, 6)
        self.label(f"{active+1:02}   /   {pages:02}", 360, 1201, 31, WHITE, "number")

    def palette(self, t):
        self.box(360, 640, 730, 1290, INK)
        self.brand(t, WHITE)
        self.label("我的衣橱色卡", 360, 196, 64, WHITE)
        name, count = self.main
        colors = self.colors.most_common(9)
        total = sum(self.colors.values())
        if len(self.colors) > 9:
            colors.append((None, total - sum(v for _, v in colors)))
        self.push(360, 630, -54*(1-ease(t/.9))+10*t, pop(t/.65))
        for j in range(48):
            self.line(0, -329, 0, -337 if j%4 else -348, SKY, 2)
            self.c.rotate(7.5)
        start = 0
        for shade, amount in colors:
            angle = 360*amount/total
            self.push(0, 0, start)
            # A segmented colour wheel weighted by the number of pieces.
            fill = swatch(shade) if shade is not None else "A8AEBD"
            self.c.drawArc(skia.Rect.MakeLTRB(-307, -307, 307, 307), -90, angle, True, paint(fill))
            self.line(0, 0, 0, -309, INK, 6)
            self.end()
            start += angle
        self.circle(0, 0, 211, INK)
        self.circle(0, 0, 190, "1A3275")
        self.end()
        if self.color_ids:
            size = 380*pop((t-.23)/.55)
            self.pic(self.color_ids[0], 360, 632+14*cos(4*t), size, size, 8*sin(3*t))
        else:
            self.flower(360, 630, 156, swatch(name), 38*t)
        self.sparkle(118, 805, 44, WHITE, t*19)
        self.sparkle(602, 440, 35, LIME, t*19)
        self.label(f"{name}色" if name and not name.endswith("色") else name or "我的原色",
                   360, 1058, 82, LIME, limit=565)
        self.label(f"有 {count} 件衣物标了这个主色" if count else "给衣物标上颜色，就能看到色卡",
                   360, 1168, 32, WHITE)

    def season(self, t):
        j = int(t/2)
        local = t-2*j
        title, word, bg, ink, accent = SEASON_ART[j]
        count, i = self.story.seasons[j]
        showcase = i is not None and not any(n for n, _ in self.story.seasons)
        if showcase:
            word = "PICK " + str(j + 1).zfill(2)
            title = str(j + 1).zfill(2)
        self.box(360, 640, 730, 1290, bg)
        self.brand(t, ink)
        q = pop(local/.45)
        self.push(360, 215, -4*(1-q), .75+.25*q)
        self.label(word, 0, 0, 162, ink, "number", 635)
        self.end()
        self.push(360, 654, 15*t, q)
        if j == 0:
            self.flower(0, 0, 329, accent, n=9)
        elif j == 1:
            self.circle(0, 0, 250, accent)
            for _ in range(24):
                self.line(0, 276, 0, 328, accent, 14)
                self.c.rotate(15)
        elif j == 2:
            for z in range(6):
                self.box(0, 0, 644-z*56, 510-z*56, accent, 233, 18)
        else:
            for _ in range(8):
                self.line(0, 0, 0, 325, accent, 18)
                for sign in (1, -1):
                    self.line(0, 218, sign*61, 279, accent, 15)
                self.c.rotate(45)
        self.end()
        self.orbit(360, 658, 386, 260, -43, local*.33, ink)
        if i is not None:
            k = pop((local-.03)/.46)
            self.pic(i, 360+580*(1-k), 640+15*sin(t*5), 492*k, 630*k, -12+12*sin(local*1.4))
        else:
            self.label(title, 360, 640, 227, ink)
        self.push(128, 420, -12+5*sin(5*t), pop(local/.4))
        self.circle(0, 0, 74, ink)
        self.label(title, 0, -4, 79, bg)
        self.end()
        self.sparkle(594, 848, 60, ink, 40*t)
        self.label(self.pieces[i].name if i is not None else title+"季衣橱", 360, 1065, 51, ink, limit=630)
        caption = f"适合{title}天的有 {count} 件" if count else f"还没有标记{title}季的衣物"
        self.label(self.pieces[i].category if showcase else caption, 360, 1162, 31, ink)
        if j < 3 and local > 1.67:
            x = mix(840, -95, ease((local-1.67)/.33))
            self.box(x+490, 640, 980, 1400, SEASON_ART[j+1][2])
            for y in range(0, 1420, 118):
                self.circle(x, y, 72, SEASON_ART[j+1][2])

    def spotlight(self, t):
        self.box(360, 640, 730, 1290, PINK)
        self.push(360, 640, 12*t)
        for _ in range(18):
            path = skia.Path()
            path.moveTo(0, 0)
            path.lineTo(-70, -820)
            path.lineTo(70, -820)
            path.close()
            self.c.drawPath(path, paint("FFCBD6"))
            self.c.rotate(20)
        self.end()
        self.brand(t, INK)
        i = self.story.highlight
        favorite = self.pieces[i].favorite
        uses = self.story.review.appearances if self.story.review else 0
        title = "穿搭里的主角" if uses else "我的收藏" if favorite else "最近加入"
        self.label(title, 360, 189, 76, INK)
        self.push(360, 683, -9+5*t, pop(t/.62))
        self.box(12, 18, 540, 765, INK, 14)
        self.box(0, 0, 540, 765, WHITE, 14)
        self.box(0, -50, 490, 615, BLUE, 6)
        self.orbit(0, -50, 230, 161, -32, t*.3, SKY)
        self.pic(i, 0, -53+13*sin(t*5), 443, 553, -4*sin(t*3))
        self.label(self.pieces[i].name, 0, 314, 42, INK, limit=480)
        self.flower(221, -321, 98, LIME, 25*t, 12)
        badge = f"{uses} 套" if uses else "收藏" if favorite else "NEW"
        self.label(badge, 221, -321, 37, INK, "cn" if uses or favorite else "wide", 138)
        self.end()
        self.dust(t, WHITE)
        if uses:
            self.label(f"{self.story.review.year} 年保存的 {uses} 套穿搭里有它", 360, 1170, 34, INK)
        else:
            self.label("M Y   F A V O R I T E" if favorite else "N E W   A R R I V A L",
                       360, 1170, 24, INK, "en")
