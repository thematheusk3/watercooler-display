"""Junta fundo + camada de informação, alterna as telas e troca para o tema do jogo aberto."""
import json
import logging
import random
import time

from . import backgrounds
from .dashboard import render_overlay
from .games import game_screen

log = logging.getLogger("watercooler")

OVERLAY_EVERY = 1.0  # os sensores são lidos uma vez por segundo
FADE_S = 0.6


class Compositor:
    def __init__(self, store, sensors, watcher=None):
        self.store = store
        self.sensors = sensors
        self.watcher = watcher
        self._version = None
        self._draft = (0, None)  # (revisão, configuração em edição ainda não salva)
        self.cfg = None
        self.index = 0
        self._bag = []        # telas que faltam mostrar nesta volta do modo aleatório
        self.started = time.time()
        self._bg = None       # (chave, fundo, início)
        self._overlay = None  # (id da tela, instante, imagem)
        self._games = {}      # jogo -> tela montada
        self._shown = None    # id da última tela exibida
        self._last = None     # última imagem, usada na transição
        self._fade = None     # (imagem anterior, início)
        self.pinned = None    # tela fixada pelo editor: índice ou "game:<chave>"
        self.current_name = ""
        self.in_game = False

    # ---- configuração ------------------------------------------------------
    def _sync(self):
        rev, draft = self._draft
        version = (self.store.version, rev)
        if version == self._version and self.cfg:
            return
        first = self.cfg is None
        self._version = version
        self.cfg = draft or self.store.get()
        self._bag = []
        if first and self.cfg["rotate"] and self.cfg["shuffle"]:
            self.index = random.choice(self._enabled())
        self._overlay = None
        self._games.clear()
        if self.index >= len(self.cfg["screens"]):
            self.index, self.started = 0, time.time()

    def set_draft(self, cfg):
        """Mostra uma configuração sem gravar; None volta para a que está salva."""
        self._draft = (self._draft[0] + 1, cfg)

    @property
    def has_draft(self):
        return self._draft[1] is not None

    def _enabled(self):
        return [i for i, s in enumerate(self.cfg["screens"]) if s["enabled"]] or [0]

    def _advance(self, now):
        screens, enabled = self.cfg["screens"], self._enabled()
        if self.index not in enabled:
            self.index, self.started = enabled[0], now
        elif self.cfg["rotate"] and len(enabled) > 1 and now - self.started >= screens[self.index]["duration"]:
            self.next_screen()

    def next_screen(self):
        self._sync()
        enabled = self._enabled()
        if self.cfg["shuffle"]:
            self.index, self.started = self._draw(enabled), time.time()
            return
        pos = enabled.index(self.index) if self.index in enabled else -1
        self.index, self.started = enabled[(pos + 1) % len(enabled)], time.time()

    def _draw(self, enabled):
        """Sorteia sem repetir: todas as telas ativas aparecem antes de alguma voltar."""
        if not self._bag:
            self._bag = random.sample(enabled, len(enabled))
            if len(enabled) > 1 and self._bag[-1] == self.index:
                self._bag.reverse()  # não mostra a mesma tela duas vezes seguidas
        return self._bag.pop()

    # ---- escolha da tela ---------------------------------------------------
    def _game(self, game):
        cache = (game["key"], game["since"])
        if cache not in self._games:
            self._games.clear()
            self._games[cache] = game_screen(game, self.cfg["game_mode"], self.cfg["screens"][0]["style"])
        return "game:" + game["key"], self._games[cache]

    def _pick(self, now):
        """Prioridade: tela aberta no editor, jogo em execução, rotação normal."""
        pin = self.pinned
        running = self.watcher.current if self.watcher else None
        if isinstance(pin, int) and 0 <= pin < len(self.cfg["screens"]):
            return pin, self.cfg["screens"][pin]
        if isinstance(pin, str) and pin.startswith("game:"):
            key = pin[5:]
            if running and running["key"] == key:
                return self._game(running)
            names = self.watcher.names if self.watcher else {}
            custom = {"custom:" + c["process"]: c["name"] for c in self.cfg["game_mode"]["custom"]}
            if key in names or key in custom:
                return self._game({"key": key, "name": names.get(key) or custom[key], "since": self.started})
        if running and self.cfg["game_mode"]["enabled"]:
            self.in_game = True
            return self._game(running)
        self._advance(now)
        return self.index, self.cfg["screens"][self.index]

    def _background(self, screen):
        key = json.dumps(screen["background"], sort_keys=True)
        if not self._bg or self._bg[0] != key:
            old, t0 = self._bg, time.time()
            built = backgrounds.build(screen["background"])
            log.debug("Fundo de %s carregado em %.1fs", screen["name"], time.time() - t0)
            self._bg = (key, built, time.time())
            if old:
                old[1].close()
        return self._bg[1], time.time() - self._bg[2]

    # ---- quadro ------------------------------------------------------------
    def frame(self):
        """Devolve (imagem RGB 960x480, animado?)."""
        self._sync()
        now = time.time()
        self.in_game = False
        sid, screen = self._pick(now)
        self.current_name = screen["name"]
        if sid != self._shown:
            if self._last is not None:
                self._fade = (self._last, None)
            self._shown = sid
        bg, bg_t = self._background(screen)
        img = bg.frame(bg_t)

        if screen["type"] != "media":
            if not self._overlay or self._overlay[0] != sid or now - self._overlay[1] >= OVERLAY_EVERY:
                self._overlay = (sid, now, render_overlay(self.sensors.snapshot(), screen))
            over = self._overlay[2]
            img = img.copy()
            img.paste(over, (0, 0), over)

        animated = bg.animated
        if self._fade:
            old, start = self._fade
            start = start or time.time()
            u = (time.time() - start) / FADE_S
            self._fade = (old, start) if u < 1 else None
            if u < 1:
                self._last = backgrounds.Image.blend(old, img, max(0.0, u))
                return self._last, True
        self._last = img
        return img, animated

    def close(self):
        if self._bg:
            self._bg[1].close()
            self._bg = None
