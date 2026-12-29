"""Configuração persistente: opções gerais + lista de telas."""
import copy
import json
import os
import re
import threading
from pathlib import Path

from .themes import THEMES, theme_screen

APP_NAME = "WaterCoolerDisplay"
CONFIG_DIR = Path(os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / APP_NAME
CONFIG_FILE = CONFIG_DIR / "config.json"
MEDIA_DIR = CONFIG_DIR / "media"

MAX_SCREENS = 60
SCREEN_TYPES = ("dashboard", "clock", "media")
LAYOUTS = ("side", "strip", "cards")
SIDES = ("left", "right")
SCENE_KEYS = ("sunset", "sakura", "neon", "summer", "comet")
BG_TYPES = ("scene", "gradient", "color", "image", "gif", "video")
FITS = ("cover", "contain", "stretch")
FONTS = ("Chakra Petch", "Rajdhani", "M PLUS Rounded")
CARDS = ("cpu", "gpu", "ram", "net", "clock")

MEDIA_EXT = {
    "image": {".png", ".jpg", ".jpeg", ".bmp", ".webp"},
    "gif": {".gif"},
    "video": {".mp4", ".mkv", ".webm", ".mov", ".avi"},
}

DEFAULT_STYLE = {
    "font": "Chakra Petch",
    "text": "#ecf1f8",
    "muted": "#8b98ac",
    "card": "#0f1723",
    "card_opacity": 0.85,
    "cpu_accent": "#38bdf8",
    "gpu_accent": "#76de62",
    "ram_accent": "#f472b6",
    "net_down": "#a78bfa",
    "net_up": "#fb923c",
}

DEFAULT_BG = {
    "type": "gradient",
    "scene": "sunset",
    "color": "#0b101b",
    "color2": "#04060b",
    "file": "",
    "fit": "cover",
    "dim": 0.35,
    "blur": 0,
    "zoom": 1.0,
    "focus_x": 0.5,
    "focus_y": 0.5,
}

DEFAULT_SCREEN = {
    "name": "Sensores",
    "type": "dashboard",
    "enabled": True,
    "duration": 20,
    "layout": "cards",
    "side": "right",
    "background": DEFAULT_BG,
    "cards": {c: True for c in CARDS},
    "clock_temps": True,
    "style": DEFAULT_STYLE,
}

DEFAULT_GAME_MODE = {"enabled": True, "layout": "strip", "side": "right", "dim": 0.12, "fps": 2, "overrides": {}, "custom": []}


def _hex(v, default):
    return v if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v) else default


def _num(v, default, lo, hi, cast=float):
    try:
        return max(lo, min(hi, cast(v)))
    except (TypeError, ValueError):
        return default


def _choice(v, options, default):
    return v if v in options else default


def safe_media_name(name):
    """Só aceita um nome de arquivo dentro de MEDIA_DIR (sem caminhos)."""
    name = Path(str(name or "")).name
    return name if name and not name.startswith(".") else ""


def media_kind(name):
    ext = Path(name).suffix.lower()
    for kind, exts in MEDIA_EXT.items():
        if ext in exts:
            return kind
    return None


def normalize_screen(s):
    s = s if isinstance(s, dict) else {}
    d = DEFAULT_SCREEN
    bg_in = s.get("background") if isinstance(s.get("background"), dict) else {}
    st_in = s.get("style") if isinstance(s.get("style"), dict) else {}
    cards_in = s.get("cards") if isinstance(s.get("cards"), dict) else {}
    bg = {
        "type": _choice(bg_in.get("type"), BG_TYPES, DEFAULT_BG["type"]),
        "scene": _choice(bg_in.get("scene"), SCENE_KEYS, "sunset"),
        "color": _hex(bg_in.get("color"), DEFAULT_BG["color"]),
        "color2": _hex(bg_in.get("color2"), DEFAULT_BG["color2"]),
        "file": safe_media_name(bg_in.get("file")),
        "fit": _choice(bg_in.get("fit"), FITS, "cover"),
        "dim": _num(bg_in.get("dim"), DEFAULT_BG["dim"], 0, 0.95),
        "blur": _num(bg_in.get("blur"), 0, 0, 30, int),
        "zoom": _num(bg_in.get("zoom"), 1, 1, 4),
        "focus_x": _num(bg_in.get("focus_x"), .5, 0, 1),
        "focus_y": _num(bg_in.get("focus_y"), .5, 0, 1),
    }
    style = {k: _hex(st_in.get(k), v) for k, v in DEFAULT_STYLE.items() if str(v).startswith("#")}
    style["font"] = _choice(st_in.get("font"), FONTS, DEFAULT_STYLE["font"])
    style["card_opacity"] = _num(st_in.get("card_opacity"), DEFAULT_STYLE["card_opacity"], 0, 1)
    return {
        "name": str(s.get("name") or d["name"])[:40],
        "type": _choice(s.get("type"), SCREEN_TYPES, d["type"]),
        "enabled": bool(s.get("enabled", True)),
        "duration": _num(s.get("duration"), d["duration"], 3, 3600, int),
        "layout": _choice(s.get("layout"), LAYOUTS, d["layout"]),
        "side": _choice(s.get("side"), SIDES, d["side"]),
        "background": bg,
        "cards": {c: bool(cards_in.get(c, True)) for c in CARDS},
        "clock_temps": bool(s.get("clock_temps", True)),
        "style": style,
    }


def normalize_game_mode(g):
    g = g if isinstance(g, dict) else {}
    d = DEFAULT_GAME_MODE
    overrides = {}
    for key, o in (g.get("overrides") if isinstance(g.get("overrides"), dict) else {}).items():
        if isinstance(o, dict):
            overrides[str(key)[:120]] = {
                "file": safe_media_name(o.get("file")),
                "accent": _hex(o.get("accent"), ""),
                "accent2": _hex(o.get("accent2"), ""),
                "zoom": _num(o.get("zoom"), 1, 1, 4),
                "focus_x": _num(o.get("focus_x"), .5, 0, 1),
                "focus_y": _num(o.get("focus_y"), .5, 0, 1),
            }
    custom = []
    for c in g.get("custom") if isinstance(g.get("custom"), list) else []:
        if isinstance(c, dict) and str(c.get("process") or "").strip():
            proc = str(c["process"]).strip()[:80]
            custom.append({"process": proc, "name": str(c.get("name") or proc).strip()[:60]})
    return {
        "enabled": bool(g.get("enabled", d["enabled"])),
        "layout": _choice(g.get("layout"), LAYOUTS, d["layout"]),
        "side": _choice(g.get("side"), SIDES, d["side"]),
        "dim": _num(g.get("dim"), d["dim"], 0, .95),
        "fps": _num(g.get("fps"), d["fps"], 1, 15, int),
        "overrides": overrides,
        "custom": custom[:50],
    }


def normalize(cfg):
    cfg = cfg if isinstance(cfg, dict) else {}
    screens = cfg.get("screens")
    screens = [normalize_screen(s) for s in screens] if isinstance(screens, list) and screens else [normalize_screen(theme_screen(t)) for t in THEMES]
    return {
        "brightness": _num(cfg.get("brightness"), 100, 0, 100, int),
        "fps": _num(cfg.get("fps"), 5, 1, 30, int),
        "fps_animated": _num(cfg.get("fps_animated"), 15, 1, 30, int),
        "rotate": bool(cfg.get("rotate", True)),
        "shuffle": bool(cfg.get("shuffle", False)),
        "screen_off_on_exit": bool(cfg.get("screen_off_on_exit", True)),
        "game_mode": normalize_game_mode(cfg.get("game_mode")),
        "screens": screens[:MAX_SCREENS],
    }


class ConfigStore:
    """Configuração compartilhada entre a bandeja, o editor e o laço do display."""

    def __init__(self, path=CONFIG_FILE):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.version = 0
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        self._data = normalize(raw)
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)

    def get(self):
        with self._lock:
            return copy.deepcopy(self._data)

    def __getitem__(self, key):
        with self._lock:
            return copy.deepcopy(self._data[key])

    def replace(self, new):
        data = normalize(new)
        with self._lock:
            self._data = data
            self.version += 1
            self._save()
        return copy.deepcopy(data)

    def update(self, **kw):
        with self._lock:
            merged = {**self._data, **kw}
        return self.replace(merged)

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)
