"""Comunicação com o display do watercooler (protocolo em PROTOCOLO.md)."""
import io
import json
import threading
import time

import serial
from serial.tools import list_ports

VID, PID = 0x33C3, 0x7788
BAUD = 2_000_000
MAX_JPEG = 80 * 1024
KEEPALIVE_S = 1.5

KEY_RESTART = 0x01
KEY_BRIGHTNESS = 0x03
KEY_INFO = 0x06
KEY_LIVE = 0x11
KEY_SCREEN_OFF = 0x14
KEY_MOTION_TIMEOUT = 0x15
STOP_BYTES = b"\xff\xd9\xff\xd9"


class DisplayError(Exception):
    pass


def find_port():
    for p in list_ports.comports():
        if p.vid == VID and p.pid == PID:
            return p.device
    return None


def packet(key, payload=b""):
    body = bytes([0x55, 0xAA]) + (len(payload) + 7).to_bytes(2, "little") + bytes([key]) + bytes(payload)
    return body + (sum(body) & 0xFFFF).to_bytes(2, "little")


class Display:
    def __init__(self, port=None):
        self.port = port
        self.ser = None
        self.info = {}
        self.width, self.height = 960, 480
        self._lock = threading.Lock()
        self._last_keepalive = 0.0
        self._quality = 90

    @property
    def connected(self):
        return self.ser is not None and self.ser.is_open

    # ---- baixo nível -------------------------------------------------------
    def _write(self, data):
        try:
            self.ser.write(data)
            self.ser.flush()
        except (serial.SerialException, OSError) as e:
            self._drop()
            raise DisplayError(f"Falha de escrita: {e}") from e

    def _read_packet(self, timeout):
        deadline = time.time() + timeout
        buf = b""
        while time.time() < deadline:
            buf += self.ser.read(self.ser.in_waiting or 1)
            i = buf.find(b"\x55\xaa")
            if i >= 0 and len(buf) >= i + 4:
                n = int.from_bytes(buf[i + 2:i + 4], "little")
                if len(buf) >= i + n:
                    pkt = buf[i:i + n]
                    return pkt[4], pkt[5:-2]
        raise DisplayError("Display não respondeu")

    def _command(self, key, payload=b"", wait=True, timeout=2.0):
        """Envia um comando; se wait, devolve o payload da resposta para essa key."""
        self.ser.reset_input_buffer()
        self._write(packet(key, payload))
        if not wait:
            return None
        deadline = time.time() + timeout
        while True:
            k, p = self._read_packet(max(0.05, deadline - time.time()))
            if k == key:
                return p

    def _drop(self):
        try:
            if self.ser:
                self.ser.close()
        except Exception:
            pass
        self.ser = None

    # ---- alto nível --------------------------------------------------------
    def connect(self, brightness=100):
        with self._lock:
            port = self.port or find_port()
            if not port:
                raise DisplayError("Display (33C3:7788) não encontrado")
            try:
                self.ser = serial.Serial(port, BAUD, timeout=0.05, write_timeout=5)
            except serial.SerialException as e:
                raise DisplayError(f"Não consegui abrir {port} (o app oficial está aberto?): {e}") from e
            self.ser.dtr = True
            try:
                self._write(STOP_BYTES)
                self._write(b"\x00\x00\x00\x00")
                time.sleep(0.2)
                info = json.loads(self._command(KEY_INFO).decode("utf-8"))
                self.info = info.get("data", info)
                self.width = int(self.info.get("width", 960))
                self.height = int(self.info.get("height", 480))
                # mesma sequência do app oficial: reacende a tela e entra no modo ao vivo
                self._command(KEY_MOTION_TIMEOUT, [0, 3])
                self._command(KEY_BRIGHTNESS, [max(0, min(100, int(brightness)))])
                self._command(KEY_LIVE)
                time.sleep(0.3)
                self._last_keepalive = time.time()
            except Exception:
                self._drop()
                raise
            return self.info

    def encode(self, img):
        """Converte a imagem para o quadro do display (JPEG com tamanho e checksum)."""
        if img.size != (self.width, self.height):
            img = img.resize((self.width, self.height))
        q = self._quality
        while True:
            out = io.BytesIO()
            img.convert("RGB").save(out, "JPEG", quality=q)
            data = out.getvalue()
            if len(data) <= MAX_JPEG or q <= 20:
                break
            q -= 5
        # sobe a qualidade aos poucos quando sobra espaço
        self._quality = min(92, q + 1) if len(data) < MAX_JPEG * 0.7 else q
        framed = len(data).to_bytes(4, "little") + data
        return framed + (sum(framed) & 0xFFFF).to_bytes(2, "little")

    def send_frame(self, frame_bytes):
        with self._lock:
            if not self.connected:
                raise DisplayError("Desconectado")
            now = time.time()
            if now - self._last_keepalive > KEEPALIVE_S:
                self._write(packet(KEY_LIVE))
                self._last_keepalive = now
            self._write(frame_bytes)
            try:
                self.ser.read(self.ser.in_waiting or 0)  # descarta confirmações
            except (serial.SerialException, OSError) as e:
                self._drop()
                raise DisplayError(str(e)) from e

    def set_brightness(self, value):
        with self._lock:
            if self.connected:
                self._write(packet(KEY_BRIGHTNESS, [max(0, min(100, int(value)))]))

    def close(self, screen_off=False):
        with self._lock:
            if not self.connected:
                return
            try:
                self._write(STOP_BYTES)
                if screen_off:
                    time.sleep(0.1)
                    self._write(packet(KEY_SCREEN_OFF, [0, 0]))
                time.sleep(0.1)
            except DisplayError:
                pass
            self._drop()
