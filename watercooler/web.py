"""Servidor local do editor (só 127.0.0.1, protegido por token)."""
import io
import json
import logging
import os
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from PIL import Image

from . import backgrounds, games
from .config import (BG_TYPES, CARDS, CONFIG_DIR, FITS, FONTS, LAYOUTS, MEDIA_DIR, SCENE_KEYS, SCREEN_TYPES,
                     media_kind, normalize_screen, safe_media_name)
from .dashboard import render_overlay
from .themes import THEMES, theme_screen

log = logging.getLogger("watercooler")
STATIC = Path(__file__).parent / "static"
SESSION_FILE = CONFIG_DIR / "editor.json"  # porta e token, legível só pelo dono
MAX_UPLOAD = 2 * 1024 ** 3


def unique_media_name(original):
    stem = re.sub(r"[^\w\-]+", "_", Path(original).stem)[:60].strip("_") or "arquivo"
    ext = Path(original).suffix.lower()
    name, n = f"{stem}{ext}", 1
    while (MEDIA_DIR / name).exists():
        n += 1
        name = f"{stem}_{n}{ext}"
    return name


def saved_token():
    """Mantém o mesmo token entre reinícios, para o editor aberto continuar funcionando."""
    try:
        tok = json.loads(SESSION_FILE.read_text(encoding="utf-8"))["token"]
        if isinstance(tok, str) and len(tok) >= 20:
            return tok
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return secrets.token_urlsafe(24)


def jpeg(img, width):
    img = img.convert("RGB")
    img.thumbnail((width, width), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=86)
    return out.getvalue()


class EditorServer:
    def __init__(self, runner, port=8765):
        self.runner = runner
        self.token = saved_token()
        self._thumbs = {}
        handler = self._make_handler()
        try:
            self.httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
        except OSError:
            self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True, name="editor")

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/#t={self.token}"

    def start(self):
        self._thread.start()
        fd = os.open(SESSION_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"port": self.port, "token": self.token}, f)
        log.info("Editor em http://127.0.0.1:%d/", self.port)
        return self

    def stop(self):
        self.httpd.shutdown()

    def theme_thumb(self, theme_id):
        """Miniatura real do tema, com os sensores do momento (guardada em memória)."""
        theme = next((t for t in THEMES if t["id"] == theme_id), None)
        if not theme:
            return None
        if theme_id not in self._thumbs:
            screen = normalize_screen(theme_screen(theme))
            img = backgrounds.build(screen["background"]).frame(6.0).convert("RGB")
            over = render_overlay(self.runner.sensors.snapshot(), screen)
            img.paste(over, (0, 0), over)
            self._thumbs[theme_id] = jpeg(img, 480)
        return self._thumbs[theme_id]

    def game_thumb(self, key):
        path = games.art(key, "library_header") or games.art(key, "library_hero")
        if not path:
            return None
        if path not in self._thumbs:
            with Image.open(path) as im:
                self._thumbs[path] = jpeg(im, 460)
        return self._thumbs[path]

    def _make_handler(server):  # noqa: N805 - fecha sobre o EditorServer
        runner = server.runner

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            # ---- utilidades ----------------------------------------------
            def _send(self, code, body=b"", ctype="application/json", extra=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _json(self, obj, code=200):
                self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

            def _query(self):
                return {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}

            def _allowed(self, need_token=True):
                host = (self.headers.get("Host") or "").split(":")[0]
                if host not in ("127.0.0.1", "localhost"):
                    return False  # evita DNS rebinding
                if not need_token:
                    return True
                tok = self.headers.get("X-Token") or self._query().get("t", "")
                return secrets.compare_digest(tok, server.token)

            def _body_json(self):
                n = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}

            # ---- rotas ---------------------------------------------------
            def do_GET(self):
                path = urlparse(self.path).path
                if path in ("/", "/index.html"):
                    if not self._allowed(need_token=False):
                        return self._send(403)
                    return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8",
                                      {"Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; "
                                                                  "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'"})
                if path.startswith("/fonts/") and self._allowed(need_token=False):
                    p = STATIC / "fonts" / Path(path).name
                    if p.suffix == ".ttf" and p.is_file():
                        return self._send(200, p.read_bytes(), "font/ttf")
                    return self._send(404)
                if not self._allowed():
                    return self._send(403)
                if path in ("/api/theme.jpg", "/api/game.jpg"):
                    q = self._query()
                    jpg = (server.theme_thumb if path == "/api/theme.jpg" else server.game_thumb)(q.get("id", ""))
                    return self._send(200, jpg, "image/jpeg") if jpg else self._send(404)
                if path == "/api/state":
                    return self._json(self._state())
                if path == "/api/live.jpg":
                    q = self._query()
                    pin = q.get("screen", "")
                    runner.editor_seen(int(pin) if pin.isdecimal() else pin if pin.startswith("game:") else None)
                    jpg = runner.last_jpeg
                    return self._send(200, jpg, "image/jpeg") if jpg else self._send(204)
                if path == "/api/thumb":
                    name = safe_media_name(self._query().get("name"))
                    p = MEDIA_DIR / name
                    if name and media_kind(name) == "image" and p.is_file():
                        return self._send(200, p.read_bytes(), "image/" + (p.suffix.lstrip(".").replace("jpg", "jpeg")))
                    return self._send(404)
                self._send(404)

            def do_PUT(self):
                if not self._allowed():
                    return self._send(403)
                if urlparse(self.path).path == "/api/config":
                    try:
                        cfg = runner.store.replace(self._body_json())
                    except ValueError:
                        return self._json({"error": "JSON inválido"}, 400)
                    return self._json(cfg)
                self._send(404)

            def do_POST(self):
                if not self._allowed():
                    return self._send(403)
                path = urlparse(self.path).path
                if path == "/api/media":
                    return self._upload()
                if path == "/api/next":
                    runner.next_screen()
                    return self._json({"ok": True})
                if path == "/api/pause":
                    runner.paused = bool(self._body_json().get("paused"))
                    return self._json({"paused": runner.paused})
                self._send(404)

            def do_DELETE(self):
                if not self._allowed():
                    return self._send(403)
                if urlparse(self.path).path == "/api/media":
                    name = safe_media_name(self._query().get("name"))
                    p = MEDIA_DIR / name
                    if name and p.is_file():
                        p.unlink()
                        return self._json({"ok": True})
                    return self._json({"error": "não encontrado"}, 404)
                self._send(404)

            def _upload(self):
                original = unquote(self.headers.get("X-Filename") or "")
                kind = media_kind(original)
                size = int(self.headers.get("Content-Length") or 0)
                if not kind:
                    return self._json({"error": "Formato não suportado"}, 400)
                if size <= 0 or size > MAX_UPLOAD:
                    return self._json({"error": "Tamanho inválido"}, 400)
                MEDIA_DIR.mkdir(parents=True, exist_ok=True)
                name = unique_media_name(original)
                tmp = MEDIA_DIR / f".{name}.part"
                left = size
                with open(tmp, "wb") as f:
                    while left > 0:
                        chunk = self.rfile.read(min(1 << 20, left))
                        if not chunk:
                            break
                        f.write(chunk)
                        left -= len(chunk)
                if left:
                    tmp.unlink(missing_ok=True)
                    return self._json({"error": "Envio incompleto"}, 400)
                tmp.replace(MEDIA_DIR / name)
                log.info("Mídia recebida: %s (%d KB)", name, size // 1024)
                return self._json({"name": name, "kind": kind})

            def _state(self):
                media = []
                if MEDIA_DIR.is_dir():
                    for p in sorted(MEDIA_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
                        kind = media_kind(p.name)
                        if kind and p.is_file() and not p.name.startswith("."):
                            media.append({"name": p.name, "kind": kind, "size": p.stat().st_size})
                return {
                    "config": runner.store.get(),
                    "status": runner.status,
                    "connected": runner.display.connected,
                    "paused": runner.paused,
                    "current": runner.compositor.current_name,
                    "media": media,
                    "themes": THEMES,
                    "games": [{"key": k, "name": n} for k, n in runner.watcher.names.items()],
                    "running": runner.watcher.current,
                    "options": {"screen_types": SCREEN_TYPES, "layouts": LAYOUTS, "scenes": SCENE_KEYS, "bg_types": BG_TYPES, "fits": FITS,
                                "fonts": FONTS, "cards": CARDS},
                }

        return Handler
