"""App de bandeja: mantém as telas no display do watercooler e serve o editor."""
import argparse
import json
import logging
import os
import signal
import sys
import threading
import time
import webbrowser
from pathlib import Path

from PIL import Image, ImageDraw

from .compositor import Compositor
from .config import APP_NAME, CONFIG_DIR, ConfigStore
from .device import Display, DisplayError
from .games import GameWatcher
from .sensors import Sensors
from .web import SESSION_FILE, EditorServer

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
PROJECT_DIR = Path(__file__).resolve().parent.parent
EDITOR_IDLE_S = 4  # editor sem pedir prévia por esse tempo = fechado

log = logging.getLogger("watercooler")


# ---- iniciar com o Windows (HKCU\...\Run) -----------------------------------
def autostart_command():
    pyw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pyw}" "{PROJECT_DIR / "run_watercooler.pyw"}"'


def autostart_enabled():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except OSError:
        return False


def set_autostart(enabled):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except OSError:
                pass


# ---- laço que alimenta o display -------------------------------------------
class Runner:
    def __init__(self, store):
        self.store = store
        self.display = Display()
        self.sensors = Sensors().start()
        self.watcher = GameWatcher(store).start()
        self.compositor = Compositor(store, self.sensors, self.watcher)
        self.status = "Iniciando…"
        self.paused = False
        self.last_jpeg = None
        self.on_status = lambda: None
        self._editor_seen = 0.0
        self._editor_pin = None
        self._draft_seen = 0.0
        self._next_connect = 0.0
        self._lut, self._lut_for = None, None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="display")

    def start(self):
        self._thread.start()

    # ---- chamados pelo editor / bandeja ----
    def editor_seen(self, pin):
        """pin: índice da tela, "game:<chave>" ou None para seguir o normal."""
        self._editor_seen = time.time()
        self._editor_pin = pin

    def preview(self, cfg):
        """Mostra a configuração em edição sem salvar. Some sozinha se o editor for fechado."""
        self._draft_seen = time.time()
        self.compositor.set_draft(cfg)

    def draft_seen(self):
        self._draft_seen = time.time()

    @property
    def editor_active(self):
        return time.time() - self._editor_seen < EDITOR_IDLE_S

    def next_screen(self):
        self._editor_pin = None
        self.compositor.pinned = None
        self.compositor.next_screen()

    def set_brightness(self, value):
        # o brilho é aplicado na imagem a cada quadro (ver _dim); o display fica sempre em 100
        self.store.update(brightness=value)

    def _dim(self, img, brightness):
        """Escurece a imagem como o app oficial faz: o comando de brilho do display não tem efeito."""
        if brightness >= 100:
            return img
        if self._lut_for != brightness:
            f = brightness / 100
            self._lut = [int(v * f) for v in range(256)] * 3
            self._lut_for = brightness
        return img.point(self._lut)

    def _set_status(self, text):
        if text != self.status:
            self.status = text
            log.info(text)
            self.on_status()

    def _try_connect(self):
        if time.time() < self._next_connect:
            return
        try:
            info = self.display.connect(100)  # hardware sempre em 100, como o app oficial
            self._set_status(f"Conectado: {info.get('width')}x{info.get('height')}")
        except DisplayError as e:
            self._next_connect = time.time() + 3
            self._set_status(f"Aguardando display: {e}")

    def _run(self):
        while not self._stop.is_set():
            t0 = time.time()
            editing = self.editor_active
            if self.compositor.has_draft and t0 - self._draft_seen > EDITOR_IDLE_S:
                self.compositor.set_draft(None)
            if self.paused:
                if self.display.connected:
                    self.display.close()
                self._set_status("Pausado")
            elif not self.display.connected:
                self._try_connect()

            if not self.display.connected and not editing:
                self._stop.wait(0.5)
                continue

            self.compositor.pinned = self._editor_pin if editing else None
            try:
                img, animated = self.compositor.frame()
                img = self._dim(img, self.compositor.cfg["brightness"])
                frame = self.display.encode(img)
                self.last_jpeg = frame[4:-2]
                if self.display.connected:
                    self.display.send_frame(frame)
            except DisplayError as e:
                self._set_status(f"Conexão perdida: {e}")
                self._stop.wait(1)
                continue
            except Exception:
                log.exception("Erro no laço do display")
                self._stop.wait(1)
                continue
            cfg = self.compositor.cfg
            if editing:
                fps = max(cfg["fps_animated"] if animated else cfg["fps"], 8)
            elif self.compositor.in_game:
                fps = cfg["game_mode"]["fps"]  # quase nada de CPU enquanto você joga
            else:
                fps = cfg["fps_animated"] if animated else cfg["fps"]
            self._stop.wait(max(0.0, 1 / fps - (time.time() - t0)))

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=3)
        self.sensors.stop()
        self.watcher.stop()
        self.compositor.close()
        self.display.close(screen_off=self.store["screen_off_on_exit"])


# ---- bandeja ---------------------------------------------------------------
def tray_icon_image():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([4, 14, 60, 50], radius=8, fill=(15, 22, 35), outline=(56, 189, 248), width=4)
    d.arc([18, 20, 46, 48], 135, 330, fill=(118, 222, 98), width=5)
    return img


def run_tray(runner, editor):
    import pystray
    from pystray import Menu, MenuItem as Item

    def brightness_item(v):
        return Item(f"{v}%", lambda: runner.set_brightness(v),
                    checked=lambda _: runner.store["brightness"] == v, radio=True)

    def toggle_pause():
        runner.paused = not runner.paused

    def toggle_autostart():
        set_autostart(not autostart_enabled())

    def quit_app(icon):
        icon.visible = False
        editor.stop()
        runner.stop()
        icon.stop()

    icon = pystray.Icon(
        APP_NAME, tray_icon_image(), "WaterCooler Display",
        menu=Menu(
            Item(lambda _: runner.status, None, enabled=False),
            Menu.SEPARATOR,
            Item("Abrir editor", lambda: webbrowser.open(editor.url), default=True),
            Item("Próxima tela", runner.next_screen),
            Item("Brilho", Menu(*[brightness_item(v) for v in (10, 25, 50, 75, 100)])),
            Item("Pausar", toggle_pause, checked=lambda _: runner.paused),
            Item("Iniciar com o Windows", toggle_autostart, checked=lambda _: autostart_enabled()),
            Item("Abrir pasta de configuração", lambda: os.startfile(CONFIG_DIR)),
            Menu.SEPARATOR,
            Item("Sair", quit_app),
        ),
    )
    runner.on_status = icon.update_menu
    runner.start()
    icon.run()


def single_instance():
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.CreateMutexW(None, False, f"Local\\{APP_NAME}")
        return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    import fcntl
    single_instance.lock = open(CONFIG_DIR / "app.lock", "w")  # fica aberto até o app sair
    try:
        fcntl.flock(single_instance.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def open_editor():
    """Abre o editor do app que já está rodando (usado pelo atalho do menu)."""
    try:
        s = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sys.exit("O WaterCooler Display não está rodando.")
    webbrowser.open(f"http://127.0.0.1:{s['port']}/#t={s['token']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Painel para o display do watercooler")
    ap.add_argument("--preview", metavar="PNG", help="só salva uma imagem da primeira tela e sai")
    ap.add_argument("--open", action="store_true", help="abre o editor do app que já está rodando")
    ap.add_argument("--console", action="store_true", help="roda sem ícone na bandeja (padrão no Linux)")
    ap.add_argument("--port", type=int, default=8765, help="porta do editor (padrão 8765)")
    ap.add_argument("--rede", action="store_true", help="atende também a rede de casa e o Tailscale (continua pedindo o token)")
    args = ap.parse_args(argv)

    if args.open:
        return open_editor()
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    store = ConfigStore()

    if args.preview:
        s = Sensors().start()
        time.sleep(2)
        img, _ = Compositor(store, s).frame()
        img.save(args.preview)
        print("Salvo em", args.preview)
        return

    headless = args.console or sys.platform != "win32"
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler()] if headless
        else [logging.FileHandler(CONFIG_DIR / "app.log", encoding="utf-8")],
    )
    if not single_instance():
        log.info("Já existe uma instância rodando")
        return

    runner = Runner(store)
    editor = EditorServer(runner, args.port, lan=args.rede).start()
    if headless:
        done = threading.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: done.set())
        runner.start()
        while not done.wait(1):
            pass
        editor.stop()
        runner.stop()
    else:
        run_tray(runner, editor)
