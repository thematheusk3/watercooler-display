"""Fundos das telas: gradiente, cor, imagem, GIF e vídeo, já ajustados para 960x480."""
import io
import logging
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter, ImageSequence

from .config import MEDIA_DIR

log = logging.getLogger("watercooler")
W, H = 960, 480
MAX_GIF_FRAMES = 600


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def gradient(c1, c2):
    top, bottom = hex_rgb(c1), hex_rgb(c2)
    col = Image.new("RGB", (1, H))
    for y in range(H):
        t = y / (H - 1)
        col.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return col.resize((W, H))


def fit_image(img, fit, fill="#000000", zoom=1.0, fx=0.5, fy=0.5):
    img = img.convert("RGB")
    if fit == "stretch":
        return img.resize((W, H), Image.LANCZOS)
    w, h = img.size
    scale = max(W / w, H / h) if fit == "cover" else min(W / w, H / h)
    if fit == "cover":
        scale *= zoom
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    img = img.resize((nw, nh), Image.LANCZOS)
    if fit == "cover":
        x, y = int((nw - W) * fx), int((nh - H) * fy)
        return img.crop((x, y, x + W, y + H))
    canvas = Image.new("RGB", (W, H), hex_rgb(fill))
    canvas.paste(img, ((W - nw) // 2, (H - nh) // 2))
    return canvas


def post(img, bg):
    if bg["blur"]:
        img = img.filter(ImageFilter.GaussianBlur(bg["blur"]))
    if bg["dim"]:
        img = ImageEnhance.Brightness(img).enhance(1 - bg["dim"])
    return img


def framing(bg):
    return bg.get("zoom", 1), bg.get("focus_x", .5), bg.get("focus_y", .5)


class Static:
    animated = False

    def __init__(self, img):
        self.img = img

    def frame(self, t):
        return self.img

    def close(self):
        pass


class Gif:
    """Quadros pré-processados guardados em JPEG para não ocupar muita memória."""

    animated = True

    def __init__(self, path, bg):
        self.frames, self.times = [], []
        total = 0.0
        with Image.open(path) as im:
            for i, fr in enumerate(ImageSequence.Iterator(im)):
                if i >= MAX_GIF_FRAMES:
                    break
                img = post(fit_image(fr.convert("RGBA"), bg["fit"], bg["color"], *framing(bg)), bg)
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=92)
                self.frames.append(buf.getvalue())
                total += max(0.02, (fr.info.get("duration") or 100) / 1000)
                self.times.append(total)
        self.total = total or 1
        self._idx, self._img = -1, None

    def frame(self, t):
        t = t % self.total
        idx = next((i for i, end in enumerate(self.times) if t < end), len(self.frames) - 1)
        if idx != self._idx:
            self._img = Image.open(io.BytesIO(self.frames[idx])).convert("RGB")
            self._idx = idx
        return self._img

    def close(self):
        self.frames = []


class Video:
    """Decodifica o vídeo em tempo real, em loop, pulando quadros se ficar para trás."""

    animated = True

    def __init__(self, path, bg):
        import av

        self.av = av
        self.bg = bg
        self.container = av.open(str(path))
        self.stream = self.container.streams.video[0]
        self.stream.thread_type = "AUTO"
        rate = self.stream.average_rate
        self.frame_dur = 1 / float(rate) if rate else 1 / 30
        self._decoder = self.container.decode(self.stream)
        self._offset = 0.0  # tempo acumulado de voltas anteriores
        self._last_t = 0.0
        self._pending = None
        self._img = Image.new("RGB", (W, H))
        self._count = 0
        self._advance(0.0)

    def _next(self):
        try:
            return next(self._decoder)
        except StopIteration:
            self.container.seek(0)
            self._decoder = self.container.decode(self.stream)
            self._offset = self._last_t + self.frame_dur
            return next(self._decoder, None)

    def _convert(self, fr):
        w, h = fr.width, fr.height
        fit = self.bg["fit"]
        if fit == "stretch":
            img = fr.to_image(width=W, height=H)
        else:
            scale = max(W / w, H / h) if fit == "cover" else min(W / w, H / h)
            if fit == "cover":
                scale *= self.bg.get("zoom", 1)
            nw, nh = max(2, round(w * scale)), max(2, round(h * scale))
            img = fr.to_image(width=nw, height=nh)
            if fit == "cover":
                _, fx, fy = framing(self.bg)
                x, y = int(max(0, nw - W) * fx), int(max(0, nh - H) * fy)
                img = img.crop((x, y, x + W, y + H))
            else:
                img = fit_image(img, fit, self.bg["color"])
        return post(img, self.bg)

    def _advance(self, pos):
        chosen = None
        while True:
            fr = self._pending or self._next()
            self._pending = None
            if fr is None:
                break
            ft = (fr.time if fr.time is not None else self._count * self.frame_dur) + self._offset
            self._count += 1
            if ft > pos and chosen is not None:
                self._pending = fr  # ainda não é hora deste quadro
                break
            chosen, self._last_t = fr, ft
            if ft >= pos:
                break
        if chosen is not None:
            self._img = self._convert(chosen)

    def frame(self, t):
        try:
            self._advance(t)
        except Exception as e:  # arquivo corrompido etc.
            log.warning("Erro no vídeo: %s", e)
        return self._img

    def close(self):
        try:
            self.container.close()
        except Exception:
            pass


def build(bg):
    """Cria o fundo descrito em `bg` (dicionário normalizado de config.background)."""
    kind = bg["type"]
    try:
        if kind == "scene":
            from .scenes import SCENES
            return SCENES[bg["scene"]](lambda img: post(img, bg))
        if kind in ("image", "gif", "video"):
            path = Path(bg["path"]) if bg.get("path") else MEDIA_DIR / bg["file"]
            if not (bg["file"] or bg.get("path")) or not path.is_file():
                raise FileNotFoundError(bg["file"] or "nenhum arquivo escolhido")
            if kind == "image":
                with Image.open(path) as im:
                    return Static(post(fit_image(im, bg["fit"], bg["color"], *framing(bg)), bg))
            if kind == "gif":
                return Gif(path, bg)
            return Video(path, bg)
        if kind == "color":
            return Static(Image.new("RGB", (W, H), hex_rgb(bg["color"])))
    except Exception as e:
        log.warning("Fundo %s indisponível (%s); usando gradiente", kind, e)
    return Static(gradient(bg["color"], bg["color2"]))
