"""Cenas originais em estilo anime, desenhadas por código e animadas em tempo real.

Cada cena tem uma base estática (desenhada em 2x uma única vez) e uma função leve que
desenha só o que se move. Nenhum arquivo externo é necessário.
"""
import glob
import math
import random

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

W, H, S = 960, 480, 2


# ---- utilidades -------------------------------------------------------------
def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def sky(stops):
    """Gradiente vertical: [(posição 0..1, '#cor'), ...]."""
    ys = np.linspace(0, 1, H * S)
    pos = [p for p, _ in stops]
    col = np.stack([np.interp(ys, pos, [rgb(c)[k] for _, c in stops]) for k in range(3)], 1)
    noise = np.random.default_rng(1).uniform(-1.2, 1.2, (H * S, W * S, 1))  # evita faixas
    arr = np.clip(col[:, None, :] + noise, 0, 255).astype("uint8")
    return Image.fromarray(arr, "RGB")


def glow(img, x, y, r, color, strength=1.0):
    """Luz aditiva suave."""
    yy, xx = np.mgrid[0:H, 0:W]
    d = np.sqrt((xx - x) ** 2 + (yy - y) ** 2) / r
    a = np.clip(1 - d, 0, 1) ** 2.2 * strength
    layer = (a[..., None] * np.array(rgb(color))).clip(0, 255).astype("uint8")
    return ImageChops.screen(img, Image.fromarray(layer, "RGB").resize(img.size, Image.BILINEAR))


def spline(points, steps=10):
    """Curva fechada suave (Catmull-Rom) passando pelos pontos."""
    n, out = len(points), []
    for i in range(n):
        p0, p1, p2, p3 = (points[(i + k - 1) % n] for k in range(4))
        for s in range(steps):
            t = s / steps
            out.append(tuple(
                0.5 * (2 * p1[k] + (p2[k] - p0[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t * t
                       + (3 * p1[k] - p0[k] - 3 * p2[k] + p3[k]) * t ** 3) for k in (0, 1)))
    return out


def poly(d, pts, color):
    d.polygon([(x * S, y * S) for x, y in pts], fill=color)


def circle(d, x, y, r, color):
    d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=color)


def cloud(img, cx, base, width, height, light, mid, shade, seed, light_dir=(-0.35, -0.5)):
    """Cúmulo de anime: três tons chapados, topo iluminado e base reta."""
    rng = random.Random(seed)
    puffs = []
    for _ in range(int(46 + width / 9 + 16 * width / height)):
        u = rng.uniform(-1, 1)
        top = (1 - abs(u) ** 1.7) * height * (0.72 + 0.28 * math.sin(u * 7 + seed))
        v = rng.random() ** 0.75
        r = (0.10 + 0.13 * rng.random()) * height * (1.15 - 0.5 * v) * (1.1 - 0.45 * abs(u))
        puffs.append((cx + u * width / 2, base - v * top, max(4, r)))
    puffs.sort(key=lambda p: p[1])
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    layer = Image.new("RGB", img.size, rgb(shade))
    d = ImageDraw.Draw(layer)
    for x, y, r in puffs:
        circle(md, x, y, r, 255)
    for tone, k, off in ((mid, 0.86, 0.22), (light, 0.62, 0.42)):
        for x, y, r in puffs:
            if tone == light and y > base - height * 0.28:
                continue
            circle(d, x + light_dir[0] * r * off * 2, y + light_dir[1] * r * off * 2, r * k, rgb(tone))
    layer = layer.filter(ImageFilter.GaussianBlur(1.6 * S))
    # a base se dissolve no céu
    fade = np.ones(H * S, "float32")
    ys = np.arange(H * S) / S
    fade = np.clip((base + height * 0.10 - ys) / (height * 0.32), 0, 1)
    m = np.asarray(mask.filter(ImageFilter.GaussianBlur(0.8 * S)), "float32") * fade[:, None]
    img.paste(layer, (0, 0), Image.fromarray(m.astype("uint8"), "L"))


def stars(img, n, seed, ymax=H):
    rng = random.Random(seed)
    d = ImageDraw.Draw(img)
    for _ in range(n):
        x, y, r = rng.uniform(0, W), rng.uniform(0, ymax), rng.choice((0.4, 0.5, 0.6, 0.9))
        c = rng.choice(((255, 255, 255), (200, 215, 255), (255, 232, 214), (160, 175, 225)))
        circle(d, x, y, r, c)


def ridge(d, base, amp, color, seed, rough=5, x0=0, x1=W):
    rng = random.Random(seed)
    ph = [(rng.uniform(0, 6.3), rng.uniform(0.6, 1.4) * (k + 1)) for k in range(rough)]
    pts = [(x0, H)]
    for x in range(x0, x1 + 1, 4):
        y = sum(math.sin(x / W * 6.3 * f + p) / (k + 1) for k, (p, f) in enumerate(ph))
        pts.append((x, base - amp * y / 1.8))
    poly(d, pts + [(x1, H)], color)


def girl(img, x, foot, h, dark, tone, rim, rim_dx=1, umbrella=None):
    """Estudante de costas, cabelo e saia ao vento, com luz de contorno."""
    k = h / 100

    def P(pts, flip=1):
        return [(x + px * k * flip, foot - py * k) for px, py in pts]

    hair = [(-8, 96), (0, 100), (8, 96), (10, 88), (10, 78), (15, 68), (24, 60), (33, 56), (24, 55), (28, 49),
            (17, 52), (12, 47), (7, 55), (0, 57), (-6, 58), (-9, 68), (-10, 86)]
    torso = [(-7, 77), (7, 77), (10, 72), (9, 60), (8, 50), (-8, 50), (-9, 60), (-10, 72)]
    skirt = [(-8, 53), (8, 53), (13, 42), (19, 34), (10, 32), (2, 34), (-6, 32), (-13, 35), (-11, 44)]
    arm_l = [(-9, 75), (-13, 64), (-14, 52), (-12, 46), (-10, 52), (-7, 64)]
    arm_r = [(9, 75), (13, 64), (13, 52), (12, 46), (9, 52), (7, 64)]
    legs = [[(-7, 36), (-1, 36), (-2, 18), (-2, 3), (-6, 3), (-7, 18)], [(1, 36), (7, 36), (7, 18), (6, 3), (2, 3), (2, 18)]]
    shoes = [[(-8, 4), (-1, 4), (-1, 0), (-8, 0)], [(1, 4), (8, 4), (8, 0), (1, 0)]]
    if umbrella:
        arm_r = [(8, 74), (13, 69), (15, 78), (17, 80), (17, 74), (15, 63), (9, 62)]

    def paint(d, dx, body, cloth, hairc, shirt):
        def sh(pts, smooth=True):
            q = [(a + dx, b) for a, b in P(pts)]
            return spline(q, 6) if smooth else q
        for g in legs:
            poly(d, sh(g), body)
        for g in shoes:
            poly(d, sh(g, False), hairc)
        for g in (arm_l, arm_r, torso):
            poly(d, sh(g), shirt)
        poly(d, sh(skirt, False), cloth)
        poly(d, sh(hair), hairc)

    d = ImageDraw.Draw(img)
    r = rgb(rim)
    paint(d, rim_dx * 1.3, r, r, r, r)
    paint(d, 0, rgb(tone), rgb(dark), rgb(dark), rgb(tone))
    # pregas da saia e mechas
    for a, b in ((-3, -6), (3, 3), (6, 11)):
        d.line([(v[0] * S, v[1] * S) for v in P([(a, 51), (b, 35)])], fill=rgb(tone), width=S)
    for pts in ([(4, 92), (7, 74), (18, 60)], [(-3, 92), (-3, 74), (2, 60)]):
        d.line([(v[0] * S, v[1] * S) for v in P(pts)], fill=rgb(tone), width=S, joint="curve")
    if umbrella:
        ux, uy = x + 13 * k, foot - 112 * k
        d.line([(ux * S, uy * S), ((x + 16 * k) * S, (foot - 72 * k) * S)], fill=rgb(rim), width=2 * S)
        R = 40 * k
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        dome = [(ux + R * math.cos(a), uy + 26 * k - 34 * k * math.sin(a)) for a in np.linspace(0, math.pi, 40)]
        scal = []
        for j in range(5):
            x0 = ux - R + j * 2 * R / 5
            scal += [(x0 + 2 * R / 5 * t, uy + 26 * k - 5 * k * math.sin(math.pi * t)) for t in np.linspace(0, 1, 8)]
        poly(ld, dome + scal, rgb(umbrella) + (238,))
        for j in range(1, 5):
            ld.line([(ux * S, (uy - 8 * k) * S), ((ux - R + j * 2 * R / 5) * S, (uy + 26 * k) * S)],
                    fill=(255, 255, 255, 70), width=S)
        img.paste(layer, (0, 0), layer)


def torii(d, cx, foot, h, color, lit):
    w = h * 1.05
    p = h * 0.055
    for sx in (-1, 1):
        x = cx + sx * w * 0.36
        poly(d, [(x - p, foot), (x + p, foot), (x + p * 0.8 - sx * h * .03, foot - h * 0.86), (x - p * 0.8 - sx * h * .03, foot - h * 0.86)], color)
    d.rectangle([(cx - w * .43) * S, (foot - h * .70) * S, (cx + w * .43) * S, (foot - h * .63) * S], fill=color)
    d.rectangle([(cx - p * .8) * S, (foot - h * .86) * S, (cx + p * .8) * S, (foot - h * .66) * S], fill=color)
    top = [(cx + u * w * .60, foot - h * (.93 + .06 * u * u)) for u in np.linspace(-1, 1, 24)]
    bot = [(cx + u * w * .55, foot - h * (.83 + .06 * u * u)) for u in np.linspace(1, -1, 24)]
    poly(d, top + bot, color)
    d.line([(a * S, b * S) for a, b in top], fill=lit, width=3 * S)


def jp_font(size):
    for pat in ("/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc", "/usr/share/fonts/**/NotoSansCJK*Bold*",
                "C:/Windows/Fonts/YuGothB.ttc", "C:/Windows/Fonts/msgothic.ttc"):
        for f in glob.glob(pat, recursive=True):
            try:
                return ImageFont.truetype(f, size * S)
            except OSError:
                pass
    return None


def petal_sprites(colors, sizes=(5, 7, 10), blur=0):
    out = []
    for c in colors:
        for s in sizes:
            for a in range(0, 360, 45):
                n = s * 4
                im = Image.new("RGBA", (n * 2, n * 2), rgb(c) + (0,))
                ImageDraw.Draw(im).polygon(
                    [(n + u * 4, n + v * 4) for u, v in
                     spline([(0, -s * .55), (s * .36, -s * .1), (s * .18, s * .5), (0, s * .36), (-s * .18, s * .5), (-s * .36, -s * .1)], 5)],
                    fill=rgb(c) + (235,))
                im = im.rotate(a, Image.BICUBIC).resize((n // 2 + 1, n // 2 + 1), Image.LANCZOS)
                if blur:
                    im = im.filter(ImageFilter.GaussianBlur(blur))
                out.append(im)
    return out


# ---- base das cenas animadas -------------------------------------------------
class Scene:
    animated = True

    def __init__(self, post=None):
        img = self.paint().resize((W, H), Image.LANCZOS)
        self.base = post(img) if post else img
        self.rng = random.Random(7)
        self.setup()

    def paint(self):
        raise NotImplementedError

    def setup(self):
        pass

    def animate(self, img, t):
        pass

    def frame(self, t):
        img = self.base.copy()
        self.animate(img, t)
        return img

    def close(self):
        pass

    def make_petals(self, colors, n, speed=26, drift=34):
        self.sprites = petal_sprites(colors)
        r = self.rng
        self.petals = [(r.uniform(0, W), r.uniform(0, H), r.uniform(.6, 1.4) * speed, r.uniform(.6, 1.4) * drift,
                        r.uniform(0, 6.3), r.randrange(len(self.sprites) // 8), r.uniform(2, 5)) for _ in range(n)]

    def draw_petals(self, img, t):
        for x, y, vy, vx, ph, kind, spin in self.petals:
            px = (x + vx * t + 14 * math.sin(t * .9 + ph)) % (W + 40) - 20
            py = (y + vy * t) % (H + 40) - 20
            sp = self.sprites[kind * 8 + int(t * spin + ph) % 8]
            img.paste(sp, (int(px), int(py)), sp)


class Sunset(Scene):
    """Fim de tarde no mar."""

    def paint(self):
        np.random.seed(3)
        im = sky([(0, "#2b2a6b"), (.22, "#6b3f97"), (.42, "#d65a8a"), (.58, "#ff9a6b"), (.68, "#ffd89a"), (1, "#ffd89a")])
        stars(im, 60, 4, 120)
        im = glow(im, 330, 318, 420, "#ffb070", .75)
        cloud(im, 760, 300, 560, 230, "#ffd0b0", "#f08a92", "#a4568f", 5, (-.7, -.1))
        cloud(im, 120, 312, 420, 150, "#ffe0b8", "#ff9d86", "#c2628c", 9, (.7, -.1))
        cloud(im, 470, 322, 300, 60, "#ffe9c4", "#ffb38c", "#e07f88", 12, (0, .3))
        d = ImageDraw.Draw(im)
        circle(d, 330, 312, 34, (255, 246, 214))
        im = glow(im, 330, 312, 150, "#ffd9a0", .9)
        d = ImageDraw.Draw(im)
        # mar
        for y in range(330 * S, H * S):
            u = (y / S - 330) / (H - 330)
            a, b = rgb("#f59a7c"), rgb("#3b2a66")
            d.line([(0, y), (W * S, y)], fill=tuple(int(a[i] + (b[i] - a[i]) * min(1, u * 1.35)) for i in range(3)))
        rng = random.Random(2)
        for _ in range(520):
            y = 331 + rng.random() ** 1.6 * 110
            sp = 14 + (y - 330) * 1.0
            x = rng.gauss(330, sp)
            w = 2 + (y - 330) * .16 * rng.random()
            d.line([((x - w) * S, y * S), ((x + w) * S, y * S)], fill=rng.choice(((255, 226, 170), (255, 196, 140), (255, 170, 130))), width=S)
        # mureta, poste e fios
        poly(d, [(0, 418), (W, 432), (W, H), (0, H)], rgb("#2a1c48"))
        d.line([(0, 418 * S), (W * S, 432 * S)], fill=rgb("#ff9f86"), width=2 * S)
        for x in range(20, W, 62):
            y = 418 + x * 14 / W
            d.rectangle([x * S, (y - 26) * S, (x + 3) * S, y * S], fill=rgb("#2a1c48"))
        d.line([(0, 392 * S), (W * S, 406 * S)], fill=rgb("#2a1c48"), width=4 * S)
        d.line([(0, 390 * S), (W * S, 404 * S)], fill=rgb("#ffb08c"), width=S)
        d.rectangle([64 * S, 60 * S, 72 * S, 422 * S], fill=rgb("#241a42"))
        for yy, ww in ((84, 44), (106, 34)):
            d.rectangle([(68 - ww) * S, yy * S, (68 + ww) * S, (yy + 5) * S], fill=rgb("#241a42"))
            for sx in (-1, 1):
                pts = [((68 + sx * ww * .8 + u * 900) * S, (yy + 150 * u * (1 - u) - 26 * u) * S) for u in np.linspace(0, 1, 40)]
                d.line(pts, fill=rgb("#33225a"), width=S)
        girl(im, 236, 436, 172, "#1f1638", "#3a2759", "#ffb48c")
        return im

    def setup(self):
        r = self.rng
        self.glints = [(330 + r.gauss(0, 1) * (16 + k), 333 + k, r.uniform(0, 6.3), r.uniform(1.5, 4)) for k in range(2, 82) for _ in (0, 1)]
        self.birds = [(r.uniform(0, 70), r.uniform(-24, 24), r.uniform(0, 6)) for _ in range(6)]

    def animate(self, img, t):
        d = ImageDraw.Draw(img)
        for x, y, ph, sp in self.glints:
            if y < 412 and not 196 < x < 292:
                a = math.sin(t * sp + ph)
                if a > .45:
                    w = 1 + (y - 330) * .09 * a
                    d.line([(x - w, y), (x + w, y)], fill=(255, 240, 200))
        bx = (t * 11) % 1300 - 150
        for ox, oy, ph in self.birds:
            x, y, f = bx + ox * 1.6, 150 + oy + 6 * math.sin(t * .4 + ph), 4 * math.sin(t * 5 + ph)
            d.line([(x - 7, y - f), (x, y), (x + 7, y - f)], fill=(66, 38, 92), width=2)


class SakuraNight(Scene):
    """Torii à beira do lago, lua cheia e pétalas."""

    def paint(self):
        im = sky([(0, "#0b1038"), (.35, "#232463"), (.6, "#5a3f8f"), (.72, "#b0689f"), (1, "#b0689f")])
        stars(im, 210, 11, 270)
        im = glow(im, 300, 150, 330, "#8f86ff", .55)
        d = ImageDraw.Draw(im)
        circle(d, 300, 150, 82, rgb("#fff3e2"))
        for x, y, r in ((275, 130, 17), (322, 172, 22), (330, 118, 10), (268, 178, 11), (300, 150, 8)):
            circle(d, x, y, r, rgb("#f3dfd3"))
        im = glow(im, 300, 150, 170, "#ffe6d0", .45)
        cloud(im, 560, 300, 520, 74, "#e0a5cf", "#8a5fae", "#4b3c86", 21, (-.6, -.3))
        cloud(im, 60, 292, 300, 60, "#e0a5cf", "#8a5fae", "#4b3c86", 8, (.6, -.3))
        d = ImageDraw.Draw(im)
        ridge(d, 318, 26, rgb("#3c3277"), 3)
        ridge(d, 338, 15, rgb("#292560"), 8)
        # lago espelhado
        top = im.crop((0, (350 - 114) * S, W * S, 350 * S)).transpose(Image.FLIP_TOP_BOTTOM)
        top = Image.blend(top, Image.new("RGB", top.size, rgb("#1a1c52")), .45)
        ImageDraw.Draw(im).rectangle([0, 350 * S, W * S, H * S], fill=rgb("#23205c"))
        im.paste(top.resize((W * S, 130 * S)), (0, 350 * S))
        d = ImageDraw.Draw(im)
        rng = random.Random(5)
        for _ in range(170):
            y = 354 + rng.random() * 120
            x, w = rng.gauss(300, 16 + (y - 350) * .35), 4 + rng.random() * 16
            d.line([((x - w) * S, y * S), ((x + w) * S, y * S)], fill=rgb(rng.choice(("#ffe9d8", "#e9b9d6", "#c59ad9"))), width=S)
        torii(d, 300, 408, 190, rgb("#a52b4b"), rgb("#ff7d8c"))
        for x in (232, 368):
            for k in range(26):
                y, w = 410 + k * 2.6, 7 + rng.random() * 5
                d.line([((x - w) * S, y * S), ((x + w) * S, y * S)], fill=rgb("#6c2350"), width=S)
        # galhos em flor, descendo do canto superior esquerdo
        tips = []

        def branch(x, y, ang, ln, wd, depth):
            x2, y2 = x + math.cos(ang) * ln, y + math.sin(ang) * ln
            d.line([(x * S, y * S), (x2 * S, y2 * S)], fill=rgb("#1c1236"), width=max(1, int(wd * S)))
            tips.append(((x + x2) / 2, (y + y2) / 2, depth))
            tips.append((x2, y2, depth))
            if depth:
                branch(x2, y2, ang * .8 + rng.uniform(-.25, .25), ln * .84, wd * .7, depth - 1)
                branch(x2, y2, ang + rng.choice((-1, 1)) * rng.uniform(.5, .9), ln * .6, wd * .5, depth - 1)

        branch(-12, 26, .16, 66, 10, 4)
        branch(-12, 96, .30, 44, 8, 4)
        branch(60, -12, .35, 60, 7, 4)
        blooms = [(x + rng.gauss(0, 9), y + rng.gauss(0, 7), rng.uniform(.5, 1))
                  for x, y, dep in tips if dep < 4 for _ in range(2)]
        for col, off, rr in (("#8c3f7d", 4, 8.5), ("#e279ab", 0, 7), ("#ffc1da", -2.5, 3.8)):
            for x, y, k in blooms:
                circle(d, x + off * .4, y + off, rr * k, rgb(col))
        return im

    def setup(self):
        self.make_petals(("#ffc1da", "#f58fba", "#ffe1ec"), 46)
        r = self.rng
        self.ripples = [(r.gauss(300, 60), r.uniform(356, 474), r.uniform(0, 6.3)) for _ in range(60)]

    def animate(self, img, t):
        d = ImageDraw.Draw(img)
        for x, y, ph in self.ripples:
            a = math.sin(t * 1.6 + ph)
            if a > .2:
                w = 3 + 12 * a
                d.line([(x - w, y), (x + w, y)], fill=(255, 226, 226))
        self.draw_petals(img, t)


class NeonRain(Scene):
    """Rua de Tóquio fictícia sob chuva."""

    SIGNS = (("電脳", 78, 96, "#ff2f92"), ("喫茶", 146, 60, "#22e3ff"), ("夜市", 480, 92, "#ffcf3f"),
             ("音楽", 612, 128, "#b56bff"), ("星屋", 742, 250, "#22e3ff"), ("猫", 872, 150, "#ff2f92"))

    def paint(self):
        im = sky([(0, "#070a24"), (.4, "#1b1550"), (.68, "#6a2382"), (.8, "#c23a8d"), (1, "#c23a8d")])
        im = glow(im, 335, 350, 380, "#ff4fa8", .6)
        rng = random.Random(14)
        d = ImageDraw.Draw(im)
        for col, lo, hi, wmin in (("#3a2272", 110, 230, 34), ("#1e1650", 60, 210, 54)):
            x = -10
            while x < W:
                w = rng.randint(wmin, wmin + 40)
                near = abs(x + w / 2 - 335) / 335
                top = 350 - rng.uniform(lo, hi) * (.35 + .8 * min(1.2, near))
                d.rectangle([x * S, top * S, (x + w) * S, 372 * S], fill=rgb(col))
                for wy in range(int(top) + 8, 340, 11):
                    for wx in range(int(x) + 6, int(x + w) - 6, 9):
                        if rng.random() < .3:
                            d.rectangle([wx * S, wy * S, (wx + 4) * S, (wy + 5) * S],
                                        fill=rgb(rng.choice(("#ffd58a", "#7fe7ff", "#ff8cc6", "#8d6ce0", "#5a3fa8"))))
                x += w + rng.randint(-4, 6)
        # prédios próximos emoldurando a rua
        for x0, x1, top, slope in ((-10, 176, 0, 50), (470, 560, 60, -20), (560, 700, 10, -20), (700, 970, 0, -40)):
            poly(d, [(x0, top), (x1, top), (x1, 384), (x0, 392)], rgb("#0d0b2c"))
            for wy in range(top + 14, 350, 24):
                for wx in range(int(x0) + 12, int(x1) - 16, 22):
                    if rng.random() < .34:
                        c = rng.choice(("#ffbf73", "#4a3a94", "#36c8e8", "#352a78"))
                        d.rectangle([wx * S, wy * S, (wx + 12) * S, (wy + 13) * S], fill=rgb(c))
        self.sign_boxes = []
        f = jp_font(27)
        for txt, x, y, c in self.SIGNS:
            h = 34 * len(txt) + 12
            box = (x, y, x + 42, y + h)
            im = glow(im, x + 21, y + h / 2, 105, c, .6)
            d = ImageDraw.Draw(im)
            d.rounded_rectangle([v * S for v in box], radius=5 * S, fill=(14, 10, 40), outline=rgb(c), width=2 * S)
            if f:
                for i, ch in enumerate(txt):
                    d.text(((x + 21) * S, (y + 23 + i * 34) * S), ch, font=f, fill=rgb(c), anchor="mm")
            self.sign_boxes.append(box)
        # asfalto molhado: reflexo esticado e borrado
        ref = im.crop((0, 170 * S, W * S, 384 * S)).transpose(Image.FLIP_TOP_BOTTOM).resize((W * S, 100 * S))
        ref = ref.resize((W // 3, 100 * S), Image.BILINEAR).resize((W * S, 100 * S), Image.BILINEAR)
        ref = Image.blend(ref, Image.new("RGB", ref.size, rgb("#0b0a2a")), .34)
        im.paste(ref, (0, 380 * S))
        d = ImageDraw.Draw(im)
        for _ in range(130):
            y = 384 + rng.random() * 94
            x, w = rng.uniform(0, W), rng.uniform(6, 34)
            d.line([((x - w) * S, y * S), ((x + w) * S, y * S)], fill=rgb(rng.choice(("#2a1a5e", "#150f3c", "#7a3a96"))), width=S)
        girl(im, 330, 448, 176, "#0b0824", "#2a1c58", "#ff7cc2", -1, umbrella="#e6316f")
        return im

    def setup(self):
        r = self.rng
        self.drops = [(r.uniform(0, W + 100), r.uniform(0, H), r.uniform(520, 820), r.uniform(9, 22), r.random()) for _ in range(150)]
        self.splash = [(r.uniform(0, W), r.uniform(396, 474), r.uniform(0, 1)) for _ in range(34)]
        box = self.sign_boxes[1]
        self.dim_sign = self.base.crop(tuple(map(int, box))).point(lambda v: int(v * .35)), (int(box[0]), int(box[1]))

    def animate(self, img, t):
        if (t % 7.3) < .5 and int(t * 14) % 3 == 0:
            img.paste(*self.dim_sign)
        d = ImageDraw.Draw(img)
        for x, y, v, ln, b in self.drops:
            py = (y + v * t) % (H + 30) - 15
            px = (x - py * .16) % (W + 40) - 10
            c = 120 + int(90 * b)
            d.line([(px, py), (px - ln * .16, py + ln)], fill=(c - 22, c - 12, min(255, c + 50)))
        for x, y, ph in self.splash:
            u = (t * 1.7 + ph) % 1
            r = 1 + 8 * u
            c = int(190 * (1 - u)) + 50
            d.ellipse([x - r, y - r * .35, x + r, y + r * .35], outline=(c, c - 20, min(255, c + 40)))


class SummerSky(Scene):
    """Céu de verão, nuvem gigante e colina ao vento."""

    def paint(self):
        im = sky([(0, "#1557c9"), (.35, "#2f8fee"), (.65, "#8bd3fb"), (.8, "#d9f4ff"), (1, "#d9f4ff")])
        im = glow(im, 60, 20, 420, "#ffffff", .5)
        cloud(im, 330, 372, 620, 330, "#ffffff", "#d8ecff", "#92bdeb", 31, (-.5, -.5))
        cloud(im, 850, 372, 480, 170, "#ffffff", "#d8ecff", "#9cc6ef", 17, (-.5, -.5))
        d = ImageDraw.Draw(im)
        ridge(d, 372, 16, rgb("#5fa6c9"), 6)
        ridge(d, 388, 10, rgb("#3f8f8a"), 9)
        hill = [(-10, 398)] + [(x, 446 - 46 * math.exp(-((x - 210) / 230) ** 2) + 6 * math.sin(x / 120)) for x in range(0, W + 8, 8)] + [(W, H), (-10, H)]
        poly(d, hill, rgb("#2f9e58"))
        rng = random.Random(3)
        for _ in range(2600):
            x = rng.uniform(0, W)
            top = 446 - 46 * math.exp(-((x - 210) / 230) ** 2) + 6 * math.sin(x / 120)
            y = top + rng.random() ** 1.3 * (H - top + 8)
            g = rng.uniform(5, 13) * (0.6 + (y - top) / 60)
            d.line([(x * S, y * S), ((x + g * .45) * S, (y - g) * S)], fill=rgb(rng.choice(("#3fb765", "#64d07a", "#22854b", "#a4e88c", "#1c7343"))), width=S)
        girl(im, 214, 412, 158, "#27345f", "#f4f8ff", "#ffffff", -1)
        for _ in range(46):
            x = rng.uniform(0, W)
            top = 448 - 46 * math.exp(-((x - 210) / 230) ** 2)
            y = rng.uniform(top, H)
            circle(d, x, y, 2.1, rgb(rng.choice(("#ffffff", "#ffe16b", "#ffb3d1"))))
        return im

    def setup(self):
        self.make_petals(("#ffffff", "#c9f59a", "#7fd36c"), 24, speed=9, drift=52)
        # nuvem fina que atravessa o céu
        m = Image.new("L", (300, 60), 0)
        d = ImageDraw.Draw(m)
        r = random.Random(8)
        for _ in range(26):
            u = r.uniform(-1, 1)
            rad = 13 * (1 - abs(u) * .7)
            x, y = 150 + u * 125, 34 - r.random() * 14 * (1 - abs(u))
            d.ellipse([x - rad * 1.6, y - rad * .7, x + rad * 1.6, y + rad * .7], fill=215)
        self.wisp = m.filter(ImageFilter.GaussianBlur(3))

    def animate(self, img, t):
        for off, y, sp in ((0, 34, 7), (560, 78, 4.5)):
            x = int((off + t * sp) % (W + 320)) - 310
            img.paste((255, 255, 255), (x, y), self.wisp)
        self.draw_petals(img, t)


class Comet(Scene):
    """Cometa sobre o vale."""

    def paint(self):
        im = sky([(0, "#050b2e"), (.35, "#10276b"), (.62, "#2a5fa8"), (.78, "#62b5c4"), (.86, "#ffd3a8"), (1, "#ffd3a8")])
        rng = np.random.default_rng(12)
        # via láctea
        neb = np.zeros((H, W), "float32")
        yy, xx = np.mgrid[0:H, 0:W]
        for size, amp in ((6, .5), (14, .3), (34, .2)):
            n = Image.fromarray((rng.random((size, size * 2)) * 255).astype("uint8")).resize((W, H), Image.BICUBIC)
            neb += np.asarray(n, "float32") / 255 * amp
        band = np.exp(-((yy - (330 - xx * .42)) / 85) ** 2)
        a = (np.clip(neb - .3, 0, 1) * band * 1.5)[..., None]
        lay = (a * np.array([150, 120, 255])).clip(0, 255).astype("uint8")
        im = ImageChops.screen(im, Image.fromarray(lay, "RGB").resize(im.size, Image.BICUBIC))
        stars(im, 620, 6, 350)
        # cometa e cauda dupla
        hx, hy = 214, 196
        tail = np.zeros((H, W, 3), "float32")
        for ang, ln, wd, col in ((-.50, 640, 25, (120, 210, 255)), (-.64, 520, 16, (255, 150, 215))):
            ux, uy = math.cos(ang), math.sin(ang)
            along = (xx - hx) * ux + (yy - hy) * uy
            across = -(xx - hx) * uy + (yy - hy) * ux
            w = 3 + np.clip(along, 0, None) / ln * wd * 1.7
            v = np.exp(-(across / w) ** 2) * np.clip(1 - along / ln, 0, 1) ** 1.3 * (along > -3)
            tail += v[..., None] * np.array(col)
        im = ImageChops.screen(im, Image.fromarray(tail.clip(0, 255).astype("uint8"), "RGB").resize(im.size, Image.BICUBIC))
        im = glow(im, hx, hy, 80, "#d8f4ff", 1)
        circle(ImageDraw.Draw(im), hx, hy, 5, (255, 255, 255))
        cloud(im, 700, 412, 700, 70, "#ffe3c4", "#a9a5cf", "#4c75a8", 41, (-.4, -.4))
        d = ImageDraw.Draw(im)
        ridge(d, 404, 24, rgb("#1f3f78"), 13)
        ridge(d, 428, 16, rgb("#142a59"), 5)
        r = random.Random(4)
        for _ in range(120):
            circle(d, r.gauss(560, 210), r.uniform(434, 458), r.choice((.7, 1, 1.3)), rgb(r.choice(("#ffd98a", "#ffb46b", "#fff0c9"))))
        hill = [(-10, H)] + [(x, 474 - 52 * math.exp(-((x - 170) / 190) ** 2)) for x in range(-10, W + 8, 8)] + [(W, H)]
        poly(d, hill, rgb("#091536"))
        for _ in range(500):
            x = r.uniform(0, W)
            y = 475 - 52 * math.exp(-((x - 170) / 190) ** 2)
            g = r.uniform(3, 9)
            d.line([(x * S, y * S), ((x + g * .4) * S, (y - g) * S)], fill=rgb("#091536"), width=S)
        girl(im, 150, 426, 132, "#081230", "#1d3468", "#8fdcff")
        return im

    def setup(self):
        r = self.rng
        self.tw = [(r.randrange(W), r.randrange(330), r.uniform(0, 6.3), r.uniform(1, 3)) for _ in range(70)]

    def animate(self, img, t):
        d = ImageDraw.Draw(img)
        for x, y, ph, sp in self.tw:
            if 120 < x < 200 and y > 285:
                continue  # não pisca sobre a personagem
            a = math.sin(t * sp + ph)
            if a > .3:
                d.point((x, y), fill=(255, 255, 255))
                if a > .85:
                    d.line([(x - 2, y), (x + 2, y)], fill=(200, 225, 255))
                    d.line([(x, y - 2), (x, y + 2)], fill=(200, 225, 255))
        # estrela cadente a cada 6 s
        k, u = int(t // 6), (t % 6) / .8
        if u < 1:
            r = random.Random(k)
            x0, y0 = r.uniform(300, 900), r.uniform(10, 120)
            for j in range(14):
                v = u - j * .018
                if v > 0:
                    c = 255 - j * 16
                    x, y = x0 - 230 * v, y0 + 110 * v
                    d.line([(x, y), (x + 4.4, y - 2.1)], fill=(c, c, 255), width=2 if j < 4 else 1)


SCENES = {"sunset": Sunset, "sakura": SakuraNight, "neon": NeonRain, "summer": SummerSky, "comet": Comet}
