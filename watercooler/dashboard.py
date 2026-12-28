"""Camadas de informação (RGBA, fundo transparente) desenhadas em 2x e reduzidas."""
import time
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 960, 480
S = 2  # supersampling

WEEKDAYS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
WEEKDAYS_FULL = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

FONT_DIR = Path(__file__).parent / "static" / "fonts"
FONT_FILES = {
    "Chakra Petch": ("ChakraPetch", {}),
    "Rajdhani": ("Rajdhani", {}),
    "M PLUS Rounded": ("MPLUSRounded1c", {"semibold": "Medium"}),
}


@lru_cache(maxsize=256)
def font(family, size, weight="regular"):
    stem, alias = FONT_FILES.get(family, FONT_FILES["Chakra Petch"])
    face = alias.get(weight) or {"semibold": "SemiBold"}.get(weight, weight.capitalize())
    if family == "Rajdhani":
        size = round(size * 1.12)  # a Rajdhani é visualmente menor
    return ImageFont.truetype(str(FONT_DIR / f"{stem}-{face}.ttf"), size * S)


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def temp_color(t, fallback):
    if t is None:
        return fallback
    if t < 60:
        return (74, 222, 128)
    if t < 75:
        return (250, 204, 21)
    if t < 85:
        return (251, 146, 60)
    return (248, 113, 113)


def fmt_rate(bps):
    for unit, div in (("MB/s", 1 << 20), ("KB/s", 1 << 10)):
        if bps >= div:
            v = bps / div
            return f"{v:.1f} {unit}" if v < 100 else f"{v:.0f} {unit}"
    return f"{bps:.0f} B/s"


def fmt_gb(b):
    return f"{b / (1 << 30):.1f}"


class Painter:
    def __init__(self, style):
        self.st = style
        self.family = style["font"]
        self.text_c = rgb(style["text"])
        self.muted = rgb(style["muted"])
        self.card_c = rgb(style["card"])
        self.card_a = int(255 * style["card_opacity"])
        self.img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    @staticmethod
    def s(*v):
        return [x * S for x in v]

    def card(self, x0, y0, x1, y1):
        if self.card_a == 0:
            return
        line = mix(self.card_c, (255, 255, 255), 0.1) + (min(255, self.card_a + 30),)
        self.d.rounded_rectangle(self.s(x0, y0, x1, y1), radius=18 * S,
                                 fill=self.card_c + (self.card_a,), outline=line, width=S)

    def pill(self, x, y, w, h):
        self.d.rounded_rectangle(self.s(x, y, x + w, y + h), radius=h * S // 2, fill=self.card_c + (max(150, self.card_a),))

    def fill_c(self, color, t):
        """Cor 'apagada' sobre o card, mantendo a transparência do card."""
        return mix(self.card_c, color, t) + (max(self.card_a, 90),)

    def text(self, xy, txt, size, color=None, weight="regular", anchor="la", shadow=False):
        f = font(self.family, size, weight)
        color = color or self.text_c
        if shadow:
            self.shadow_text(xy, txt, f, anchor)
        self.d.text(self.s(*xy), txt, font=f, fill=color + (255,), anchor=anchor)

    def shadow_text(self, xy, txt, f, anchor):
        pos = self.s(xy[0] + 1, xy[1] + 2)
        pad = 14 * S
        l, t, r, b = self.d.textbbox(pos, txt, font=f, anchor=anchor)
        l, t = max(0, int(l) - pad), max(0, int(t) - pad)
        r, b = min(self.img.width, int(r) + pad), min(self.img.height, int(b) + pad)
        layer = Image.new("RGBA", (r - l, b - t), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((pos[0] - l, pos[1] - t), txt, font=f, fill=(0, 0, 0, 170), anchor=anchor)
        self.img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(4 * S)), (l, t))

    def text_width(self, txt, size, weight="regular"):
        return self.d.textlength(txt, font=font(self.family, size, weight)) / S

    def ring(self, cx, cy, r, width, frac, color):
        box = self.s(cx - r, cy - r, cx + r, cy + r)
        self.d.arc(box, 135, 405, fill=self.fill_c((255, 255, 255), 0.1), width=width * S)
        frac = max(0.0, min(1.0, frac or 0))
        if frac > 0.005:
            end = 135 + 270 * frac
            self.d.arc(box, 135, end, fill=color + (255,), width=width * S)
            # pontas arredondadas
            import math
            rr = r - width / 2
            for ang in (135, end):
                px, py = cx + rr * math.cos(math.radians(ang)), cy + rr * math.sin(math.radians(ang))
                self.d.ellipse(self.s(px - width / 2, py - width / 2, px + width / 2, py + width / 2), fill=color + (255,))

    def bar(self, x0, y0, x1, y1, frac, color):
        r = (y1 - y0) // 2 * S
        self.d.rounded_rectangle(self.s(x0, y0, x1, y1), radius=r, fill=self.fill_c((255, 255, 255), 0.1))
        frac = max(0.0, min(1.0, frac or 0))
        if frac > 0.01:
            xe = x0 + max(y1 - y0, (x1 - x0) * frac)
            self.d.rounded_rectangle(self.s(x0, y0, xe, y1), radius=r, fill=color + (255,))

    def spark(self, x0, y0, x1, y1, values, color, vmax=None, fill=True, n=90):
        vals = list(values)[-n:]
        if len(vals) < 2:
            return
        top = vmax if vmax else max(max(vals), 1)
        step = (x1 - x0) / (n - 1)
        start = x1 - step * (len(vals) - 1)
        pts = [(start + i * step, y1 - (y1 - y0) * min(v / top, 1)) for i, v in enumerate(vals)]
        if fill:
            poly = pts + [(pts[-1][0], y1), (pts[0][0], y1)]
            self.d.polygon([(x * S, y * S) for x, y in poly], fill=self.fill_c(color, 0.22))
        self.d.line([(x * S, y * S) for x, y in pts], fill=color + (255,), width=2 * S, joint="curve")

    def arrow(self, cx, cy, up, color):
        k = -1 if up else 1
        self.d.line(self.s(cx, cy - 7 * k, cx, cy + 3 * k), fill=color + (255,), width=3 * S)
        self.d.polygon(self.s(cx - 7, cy + 1 * k, cx + 7, cy + 1 * k, cx, cy + 9 * k), fill=color + (255,))

    def result(self):
        # reduz com alfa pré-multiplicado para não criar bordas escuras
        return self.img.convert("RGBa").resize((W, H), Image.LANCZOS).convert("RGBA")


# ---- cards -----------------------------------------------------------------
def device_card(p, box, label, name, accent, util, temp, stats, history):
    x0, y0, x1, y1 = box
    p.card(*box)
    p.text((x0 + 22, y0 + 18), label, 15, accent, "bold")
    p.text((x0 + 22 + p.text_width(label, 15, "bold") + 10, y0 + 18), name, 15, p.muted)

    cx, cy = x0 + 112, y0 + 142
    p.ring(cx, cy, 78, 14, (util or 0) / 100, accent)
    p.text((cx, cy - 4), f"{util:.0f}%" if util is not None else "—", 40, None, "semibold", "mm")
    p.text((cx, cy + 32), "USO", 12, p.muted, "semibold", "mm")

    wide = x1 - x0 > 640
    rx = x0 + 228
    p.text((rx, y0 + 66), "TEMPERATURA", 12, p.muted, "semibold")
    p.text((rx - 3, y0 + 80), f"{temp:.0f}°" if temp is not None else "—", 58,
           temp_color(temp, p.muted), "semibold")
    sx0, sx1, sy = (x0 + 460, x1 - 30, y0 + 70) if wide else (rx, x1 - 22, y0 + 162)
    for k, v in stats:
        p.text((sx0, sy), k, 13 if not wide else 16, p.muted)
        p.text((sx1, sy), v, 15 if not wide else 19, None, "semibold", "ra")
        sy += 26 if not wide else 36
    p.spark(x0 + 22, y1 - 44, x1 - 22, y1 - 16, history, accent, vmax=100)


def ram_card(p, box, d, accent):
    x0, y0, x1, y1 = box
    p.card(*box)
    p.text((x0 + 22, y0 + 18), "MEMÓRIA", 13, p.muted, "semibold")
    used, total = d.get("ram_used", 0), d.get("ram_total", 1) or 1
    p.text((x0 + 20, y0 + 40), fmt_gb(used), 44, None, "semibold")
    p.text((x0 + 24 + p.text_width(fmt_gb(used), 44, "semibold"), y0 + 74), f"/ {total / (1 << 30):.0f} GB", 17, p.muted)
    p.bar(x0 + 22, y1 - 38, x1 - 22, y1 - 26, used / total, accent)


def net_card(p, box, d, c_down, c_up):
    x0, y0, x1, y1 = box
    p.card(*box)
    p.text((x0 + 22, y0 + 18), "REDE", 13, p.muted, "semibold")
    half = (x1 - x0) / 2
    for i, (key, c) in enumerate((("net_down", c_down), ("net_up", c_up))):
        bx = x0 + 22 + i * (half - 10)
        p.arrow(bx + 8, y0 + 57, key == "net_up", c)
        p.text((bx + 22, y0 + 44), fmt_rate(d.get(key, 0)), 20, None, "semibold")
    hist = d.get("history", {})
    down, up = hist.get("net_down", []), hist.get("net_up", [])
    top = max([1024 * 64] + down + up)
    p.spark(x0 + 22, y0 + 86, x1 - 22, y1 - 18, down, c_down, vmax=top)
    p.spark(x0 + 22, y0 + 86, x1 - 22, y1 - 18, up, c_up, vmax=top, fill=False)


def clock_card(p, box, d, now):
    x0, y0, x1, y1 = box
    p.card(*box)
    hhmm = time.strftime("%H:%M", now)
    p.text((x0 + 22, y0 + 6), hhmm, 66, None, "semibold")
    p.text((x0 + 26 + p.text_width(hhmm, 66, "semibold"), y0 + 47), time.strftime(":%S", now), 22, p.muted, "semibold")
    p.text((x0 + 24, y1 - 52), f"{WEEKDAYS[now.tm_wday]}, {now.tm_mday} {MONTHS[now.tm_mon - 1]}", 18, p.muted)
    up_h = int(d.get("uptime", 0) // 3600)
    txt = f"ligado há {up_h // 24}d {up_h % 24}h" if up_h >= 24 else f"ligado há {up_h}h"
    p.text((x1 - 22, y1 - 48), txt, 13, mix(p.muted, p.card_c, 0.35), anchor="ra")


# ---- telas -----------------------------------------------------------------
def _row(keys, y0, y1, gap=12, x0=16, x1=944):
    if not keys:
        return {}
    w = (x1 - x0 - gap * (len(keys) - 1)) / len(keys)
    return {k: (round(x0 + i * (w + gap)), y0, round(x0 + i * (w + gap) + w), y1) for i, k in enumerate(keys)}


def _device(d, which):
    """Dados de CPU/GPU no formato usado pelos layouts compactos."""
    if which == "cpu":
        extra = f"{d['cpu_clock'] / 1000:.1f} GHz" if d.get("cpu_clock") else ""
        if d.get("cpu_power") is not None:
            extra = f"{d['cpu_power']:.0f} W"
        return "CPU", d.get("cpu_name", ""), d.get("cpu_temp"), d.get("cpu_util"), extra
    extra = f"{d['gpu_power']:.0f} W" if d.get("gpu_power") is not None else ""
    return "GPU", d.get("gpu_name", ""), d.get("gpu_temp"), d.get("gpu_util"), extra


def hot(temp, normal):
    """Só muda de cor quando a temperatura pede atenção."""
    return normal if temp is None or temp < 80 else ((251, 146, 60) if temp < 88 else (255, 107, 107))


def pct(v):
    return f"{v:.0f}%" if v is not None else "—"


def deg(v):
    return f"{v:.0f}°" if v is not None else "—"


def compact_device(p, box, data, accent, history):
    label, name, temp, util, extra = data
    x0, y0, x1, y1 = box
    p.card(*box)
    mid = (y0 + y1) / 2
    p.text((x0 + 20, y0 + 14), label, 20, accent, "bold")
    p.text((x1 - 20, y0 + 16), name, 17, p.muted, anchor="ra")
    p.text((x0 + 18, mid + 6), deg(temp), 66, hot(temp, p.text_c), "bold", "lm")
    p.text((x1 - 20, mid - 4), pct(util), 34, None, "semibold", "rm")
    if extra:
        p.text((x1 - 20, mid + 26), extra, 17, p.muted, "regular", "rm")
    p.spark(x0 + 160, mid - 22, x1 - 122, mid + 30, history, accent, vmax=100, n=60)
    p.bar(x0 + 20, y1 - 20, x1 - 20, y1 - 12, (util or 0) / 100, accent)


def render_side(d, screen, now):
    st, cards, hist = screen["style"], screen["cards"], d.get("history", {})
    p = Painter(st)
    x0, x1 = (24, 424) if screen["side"] == "left" else (536, 936)
    y, bottom, gap = 24, 456, 10
    if cards.get("clock"):
        p.text((x0 + 2, y + 32), time.strftime("%H:%M", now), 62, None, "bold", "lm", shadow=True)
        p.text((x1 - 2, y + 20), WEEKDAYS_FULL[now.tm_wday].split("-")[0], 20, None, "semibold", "rm", shadow=True)
        p.text((x1 - 2, y + 46), f"{now.tm_mday} {MONTHS[now.tm_mon - 1]}", 20, None, "regular", "rm", shadow=True)
        y += 76
    small = [k for k in ("ram", "net") if cards.get(k)]
    devices = [k for k in ("cpu", "gpu") if cards.get(k)]
    if small:
        sy = bottom - 78
        for k, box in _row(small, sy, bottom, gap, x0, x1).items():
            p.card(*box)
            bx0, _, bx1, _ = box
            if k == "ram":
                used, total = d.get("ram_used", 0), d.get("ram_total", 1) or 1
                p.text((bx0 + 18, sy + 24), "RAM", 18, rgb(st["ram_accent"]), "bold", "lm")
                p.text((bx1 - 18, sy + 24), f"{used / (1 << 30):.0f}/{total / (1 << 30):.0f} GB", 20, None, "semibold", "rm")
                p.bar(bx0 + 18, sy + 52, bx1 - 18, sy + 60, used / total, rgb(st["ram_accent"]))
            else:
                for i, (up, key) in enumerate(((False, "net_down"), (True, "net_up"))):
                    ly, c = sy + 24 + i * 31, rgb(st[key])
                    p.arrow(bx0 + 25, ly, up, c)
                    p.text((bx1 - 18, ly), fmt_rate(d.get(key, 0)), 20, None, "semibold", "rm")
        bottom = sy - gap
    if devices:
        h = min(150, (bottom - y - gap * (len(devices) - 1)) / len(devices))
        for k in devices:
            compact_device(p, (x0, y, x1, y + h), _device(d, k), rgb(st[k + "_accent"]), hist.get(k + "_util", []))
            y += h + gap
    return p.result()


def played(since):
    m = max(0, int(time.time() - since)) // 60
    return f"jogando há {m // 60}h{m % 60:02d}" if m >= 60 else f"jogando há {m} min"


@lru_cache(maxsize=8)
def _logo(path, w, h):
    with Image.open(path) as im:
        im = im.convert("RGBA")
        box = im.getbbox()
        im = im.crop(box) if box else im
        im.thumbnail((w * S, h * S), Image.LANCZOS)
        return im.copy()


def _logo_or_name(p, game):
    """Logo do jogo no alto à esquerda (ou o nome, se não houver logo). Devolve a altura usada."""
    try:
        logo = _logo(game["logo"], 330, 130) if game.get("logo") else None
    except OSError:
        logo = None
    if logo is None:
        p.text((32, 28), game["name"][:26], 40, None, "bold", shadow=True)
        return 84
    pad = 16 * S
    sh = Image.new("RGBA", (logo.width + 2 * pad, logo.height + 2 * pad), (0, 0, 0, 0))
    sh.paste((0, 0, 0, 200), (pad, pad), logo.getchannel("A"))
    p.img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(7 * S)), (28 * S - pad, 26 * S - pad))
    p.img.alpha_composite(logo, (28 * S, 26 * S))
    return 26 + logo.height // S + 10


def render_strip(d, screen, now):
    st, cards, game = screen["style"], screen["cards"], screen.get("game")
    p = Painter(st)
    if game:
        y = _logo_or_name(p, game)
        txt = played(game["since"])
        p.pill(28, y, p.text_width(txt, 19, "semibold") + 28, 34)
        p.text((42, y + 17), txt, 19, None, "semibold", "lm")
    if cards.get("clock"):
        if game:
            hhmm = time.strftime("%H:%M", now)
            w = p.text_width(hhmm, 40, "bold") + 32
            p.pill(940 - w, 20, w, 54)
            p.text((924, 47), hhmm, 40, None, "bold", "rm")
        else:
            p.text((30, 62), time.strftime("%H:%M", now), 80, None, "bold", "lm", shadow=True)
            p.text((34, 118), f"{WEEKDAYS_FULL[now.tm_wday]}, {now.tm_mday} {MONTHS[now.tm_mon - 1]}", 23, None, "semibold", "lm", shadow=True)
    keys = [k for k in ("cpu", "gpu", "ram", "net") if cards.get(k)]
    if not keys:
        return p.result()
    y0, y1 = 344, 460
    p.card(20, y0, 940, y1)
    weight = {"cpu": 1.25, "gpu": 1.25, "ram": 1, "net": 1}
    unit, x = 920 / sum(weight[k] for k in keys), 20
    for i, k in enumerate(keys):
        w = unit * weight[k]
        a, b = x + 24, x + w - 24
        if i:
            p.d.line(p.s(x, y0 + 22, x, y1 - 22), fill=p.fill_c((255, 255, 255), .22), width=S)
        if k in ("cpu", "gpu"):
            label, _, temp, util, extra = _device(d, k)
            c = rgb(st[k + "_accent"])
            p.text((a, y0 + 26), label, 20, c, "bold", "lm")
            p.text((a - 2, y0 + 66), deg(temp), 54, hot(temp, p.text_c), "bold", "lm")
            p.text((b, y0 + 60), pct(util), 30, None, "semibold", "rm")
            p.text((b, y0 + 26), extra, 18, p.muted, "regular", "rm")
            p.bar(a, y1 - 19, b, y1 - 11, (util or 0) / 100, c)
        elif k == "ram":
            c = rgb(st["ram_accent"])
            rows = [("RAM", d.get("ram_used", 0), d.get("ram_total", 1))]
            if d.get("vram_total"):
                rows.append(("VRAM", d["vram_used"], d["vram_total"]))
            for r, (lb, used, total) in enumerate(rows):
                ry = y0 + 28 + r * 45
                p.text((a, ry), lb, 18, c, "bold", "lm")
                p.text((b, ry), f"{used / (1 << 30):.0f}/{total / (1 << 30):.0f} GB", 20, None, "semibold", "rm")
                p.bar(a, ry + 15, b, ry + 22, used / (total or 1), c)
        else:
            for r, (up, key) in enumerate(((False, "net_down"), (True, "net_up"))):
                ry = y0 + 38 + r * 40
                p.arrow(a + 7, ry, up, rgb(st[key]))
                p.text((b, ry), fmt_rate(d.get(key, 0)), 21, None, "semibold", "rm")
        x += w
    return p.result()


def render_dashboard(d, screen, now=None):
    now = now or time.localtime()
    layout = screen.get("layout", "cards")
    if layout == "side":
        return render_side(d, screen, now)
    if layout == "strip":
        return render_strip(d, screen, now)
    return render_cards(d, screen, now)


def render_cards(d, screen, now):
    st = screen["style"]
    p = Painter(st)
    cards = screen["cards"]
    top = [k for k in ("cpu", "gpu") if cards.get(k)]
    bottom = [k for k in ("ram", "net", "clock") if cards.get(k)]
    top_h, bot_h, gap = 284, 152, 12
    total = (top_h if top else 0) + (bot_h if bottom else 0) + (gap if top and bottom else 0)
    y = (H - total) // 2
    boxes = {}
    if top:
        boxes.update(_row(top, y, y + top_h))
        y += top_h + gap
    if bottom:
        boxes.update(_row(bottom, y, y + bot_h))

    hist = d.get("history", {})
    if "cpu" in boxes:
        device_card(p, boxes["cpu"], "CPU", d.get("cpu_name", ""), rgb(st["cpu_accent"]),
                    d.get("cpu_util"), d.get("cpu_temp"),
                    ([("Consumo", f"{d['cpu_power']:.0f} W")] if d.get("cpu_power") is not None else []) + [("Clock", f"{d['cpu_clock'] / 1000:.2f} GHz" if d.get("cpu_clock") else "—")],
                    hist.get("cpu_util", []))
    if "gpu" in boxes:
        vram = f"{fmt_gb(d['vram_used'])} / {d['vram_total'] / (1 << 30):.0f} GB" if d.get("vram_total") else "—"
        device_card(p, boxes["gpu"], "GPU", d.get("gpu_name", ""), rgb(st["gpu_accent"]),
                    d.get("gpu_util"), d.get("gpu_temp"),
                    [("Consumo", f"{d['gpu_power']:.0f} W" if d.get("gpu_power") is not None else "—"),
                     ("VRAM", vram),
                     ("Ventoinha", f"{d['gpu_fan']:.0f}%" if d.get("gpu_fan") is not None else "—")],
                    hist.get("gpu_util", []))
    if "ram" in boxes:
        ram_card(p, boxes["ram"], d, rgb(st["ram_accent"]))
    if "net" in boxes:
        net_card(p, boxes["net"], d, rgb(st["net_down"]), rgb(st["net_up"]))
    if "clock" in boxes:
        clock_card(p, boxes["clock"], d, now)
    return p.result()


def render_clock(d, screen, now=None):
    now = now or time.localtime()
    st = screen["style"]
    p = Painter(st)
    if p.card_a:
        p.card(150, 70, 810, 410)
    hhmm = time.strftime("%H:%M", now)
    p.text((W / 2, 205), hhmm, 150, None, "semibold", "mm", shadow=True)
    p.text((W / 2, 300), f"{WEEKDAYS_FULL[now.tm_wday]}, {now.tm_mday} de {MONTHS[now.tm_mon - 1]}",
           26, p.muted, "regular", "mm", shadow=True)
    if screen.get("clock_temps"):
        parts = []
        if d.get("cpu_temp") is not None:
            parts.append(("CPU", d["cpu_temp"], rgb(st["cpu_accent"])))
        if d.get("gpu_temp") is not None:
            parts.append(("GPU", d["gpu_temp"], rgb(st["gpu_accent"])))
        widths = [p.text_width(f"{lbl} ", 22, "bold") + p.text_width(f"{v:.0f}°", 22, "semibold") for lbl, v, _ in parts]
        x = W / 2 - (sum(widths) + 40 * (len(parts) - 1)) / 2
        for (lbl, v, c), w in zip(parts, widths):
            p.text((x, 350), f"{lbl} ", 22, c, "bold", shadow=True)
            p.text((x + p.text_width(f"{lbl} ", 22, "bold"), 350), f"{v:.0f}°", 22, None, "semibold", shadow=True)
            x += w + 40
    return p.result()


def render_overlay(d, screen, now=None):
    if screen["type"] == "dashboard":
        return render_dashboard(d, screen, now)
    if screen["type"] == "clock":
        return render_clock(d, screen, now)
    return None  # "media": só o fundo
