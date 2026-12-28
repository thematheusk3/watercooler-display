"""Detecta o jogo em execução e monta um tema com a arte que a Steam já guarda no disco."""
import colorsys
import logging
import re
import threading
import time
from pathlib import Path

import psutil
from PIL import Image

log = logging.getLogger("watercooler")

POLL_S = 3
GONE_POLLS = 2  # leituras seguidas sem o jogo antes de voltar ao tema normal
STEAM_DIRS = [Path.home() / ".local/share/Steam", Path.home() / ".steam/steam",
              Path.home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
              Path("C:/Program Files (x86)/Steam")]
NOT_GAMES = re.compile(r"^(proton|steam linux runtime|steamworks|steamvr)", re.I)
APPID = re.compile(r"^AppId=(\d+)$")


def steam_root():
    return next((d for d in STEAM_DIRS if (d / "steamapps").is_dir()), None)


def installed_games():
    """{appid: nome} de todas as bibliotecas da Steam."""
    root = steam_root()
    if not root:
        return {}
    libs = {root}
    try:
        text = (root / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        libs |= {Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)}
    except OSError:
        pass
    games = {}
    for lib in libs:
        for acf in (lib / "steamapps").glob("appmanifest_*.acf"):
            try:
                text = acf.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            appid, name = re.search(r'"appid"\s+"(\d+)"', text), re.search(r'"name"\s+"([^"]+)"', text)
            if appid and name and not NOT_GAMES.match(name[1]):
                games[appid[1]] = name[1]
    return dict(sorted(games.items(), key=lambda g: g[1].lower()))


def art(appid, kind):
    """Caminho da arte local: kind = library_hero, logo, library_header, library_600x900."""
    root = steam_root()
    if not root or not str(appid).isdigit():
        return None
    base = root / "appcache/librarycache" / str(appid)
    for ext in ("jpg", "png"):
        hit = next(iter(sorted(base.rglob(f"{kind}.{ext}"))), None) if base.is_dir() else None
        if hit:
            return hit
    return None


def palette(path):
    """Duas cores vivas e distintas da arte, clareadas para ler sobre fundo escuro."""
    try:
        with Image.open(path) as im:
            q = im.convert("RGB").resize((96, 48)).quantize(24)
        pal, scored = q.getpalette(), []
        for n, i in q.getcolors():
            h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in pal[i * 3:i * 3 + 3]))
            if l > .12:
                scored.append((s * (n ** .35) * (1 - abs(l - .55)), h, l, s))
        scored.sort(reverse=True)
        first = scored[0]
        second = next((c for c in scored[1:] if min(abs(c[1] - first[1]), 1 - abs(c[1] - first[1])) > .09), None)
        out = [_vivid(first[1], first[3])]
        out.append(_vivid(second[1], second[3]) if second else _vivid(first[1] + .08, first[3]))
        return out
    except (OSError, IndexError, ValueError):
        return ["#38bdf8", "#f472b6"]


def _vivid(h, s):
    r, g, b = colorsys.hls_to_rgb(h % 1, .70, max(.68, min(.95, s * 1.3)))
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))


def scan(custom=()):
    """Devolve {key, name, since} do jogo aberto, ou None.

    A Steam no Linux inicia todo jogo com "SteamLaunch AppId=N" na linha de comando, e esse
    processo termina junto com o jogo. Os demais jogos são achados pelo nome do processo.
    """
    rules = [(c["process"].lower(), c) for c in custom if c["process"]]
    found = None
    for p in psutil.process_iter(["name", "cmdline", "create_time"]):
        args = p.info["cmdline"] or []
        if "SteamLaunch" in args:
            m = next((m for m in map(APPID.match, args) if m), None)
            if m:
                return {"key": m[1], "name": None, "since": p.info["create_time"]}
        if rules and found is None:
            names = {(p.info["name"] or "").lower(), re.split(r"[/\\]", args[0])[-1].lower() if args else ""}
            for proc, c in rules:
                if proc in names:
                    found = {"key": "custom:" + c["process"], "name": c["name"], "since": p.info["create_time"]}
    return found


class GameWatcher:
    """Procura jogos em segundo plano; `current` é o jogo aberto ou None."""

    def __init__(self, store):
        self.store = store
        self.current = None
        self.names = installed_games()
        self._missing = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="games")

    def start(self):
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()

    def poll(self):
        gm = self.store["game_mode"]
        game = scan(gm["custom"]) if gm["enabled"] else None
        if game:
            if not game["name"]:
                if game["key"] not in self.names:
                    self.names = installed_games()  # instalado depois que o app abriu
                game["name"] = self.names.get(game["key"], "Jogo")
            if not self.current or self.current["key"] != game["key"]:
                log.info("Jogo detectado: %s", game["name"])
            self.current, self._missing = game, 0
        elif self.current:
            self._missing += 1
            if self._missing >= GONE_POLLS or not gm["enabled"]:
                log.info("Jogo encerrado: %s", self.current["name"])
                self.current = None

    def _run(self):
        while not self._stop.is_set():
            try:
                self.poll()
            except Exception:
                log.exception("Erro ao procurar jogos")
            self._stop.wait(POLL_S)


def game_screen(game, gm, base_style):
    """Monta a tela do jogo a partir da arte local e dos ajustes do usuário."""
    key = game["key"]
    own = gm["overrides"].get(key, {})
    hero = art(key, "library_hero") or art(key, "library_header")
    logo = art(key, "logo")
    accents = palette(hero) if hero else ["#38bdf8", "#f472b6"]
    if own.get("accent"):
        accents[0] = own["accent"]
    if own.get("accent2"):
        accents[1] = own["accent2"]
    file, kind = own.get("file", ""), "image"
    if file:
        from .config import media_kind
        kind = media_kind(file) or "image"
    elif not hero:
        kind = "scene"
    return {
        "name": game["name"], "type": "dashboard", "enabled": True, "duration": 600,
        "layout": gm["layout"], "side": gm["side"],
        "background": {
            "type": kind, "scene": "neon", "color": "#0b101b", "color2": "#04060b", "file": file,
            "path": "" if file or not hero else str(hero), "fit": "cover", "dim": gm["dim"], "blur": 0,
            "zoom": own.get("zoom", 1.0), "focus_x": own.get("focus_x", .5), "focus_y": own.get("focus_y", .5),
        },
        "cards": {"cpu": True, "gpu": True, "ram": True, "net": False, "clock": True},
        "clock_temps": True,
        "style": {**base_style, "cpu_accent": accents[0], "gpu_accent": accents[1], "ram_accent": accents[0],
                  "text": "#f8fafc", "muted": "#c3cbd9", "card": "#080b14", "card_opacity": .66},
        "game": {"name": game["name"], "since": game["since"], "logo": str(logo) if logo else ""},
    }


if __name__ == "__main__":
    t = time.time()
    print(scan(), f"{(time.time() - t) * 1000:.0f} ms")
