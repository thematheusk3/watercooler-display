"""Teste do protocolo do display do WaterCooler (ver PROTOCOLO.md).

Uso:
    python teste_display.py info            # só lê as informações do display
    python teste_display.py anim [segundos] # envia uma animação de teste
"""
import io
import json
import sys
import time

import serial
from serial.tools import list_ports
from PIL import Image, ImageDraw, ImageFont

VID, PID = 0x33C3, 0x7788
BAUD = 2_000_000
MAX_JPEG = 80 * 1024


def find_port():
    for p in list_ports.comports():
        if p.vid == VID and p.pid == PID:
            return p.device
    raise SystemExit("Display (33C3:7788) não encontrado.")


def packet(key, payload=b""):
    body = bytes([0x55, 0xAA]) + (len(payload) + 7).to_bytes(2, "little") + bytes([key]) + bytes(payload)
    return body + (sum(body) & 0xFFFF).to_bytes(2, "little")


def read_packet(ser, timeout=3.0):
    """Lê um pacote 55 AA ... da porta e devolve (key, payload)."""
    deadline = time.time() + timeout
    buf = b""
    while time.time() < deadline:
        buf += ser.read(ser.in_waiting or 1)
        i = buf.find(b"\x55\xaa")
        if i >= 0 and len(buf) >= i + 4:
            n = int.from_bytes(buf[i + 2:i + 4], "little")
            if len(buf) >= i + n:
                pkt = buf[i:i + n]
                return pkt[4], pkt[5:-2]
    raise TimeoutError(f"Sem resposta (recebido: {buf.hex()})")


def open_display():
    port = find_port()
    ser = serial.Serial(port, BAUD, timeout=0.1, write_timeout=5)
    ser.dtr = True
    print(f"Porta {port} aberta")
    # "limpar" como o app oficial faz
    ser.write(b"\xff\xd9\xff\xd9")
    ser.write(b"\x00\x00\x00\x00")
    ser.flush()
    time.sleep(0.2)
    ser.reset_input_buffer()
    return ser


def get_info(ser):
    ser.write(packet(0x06))
    ser.flush()
    _, payload = read_packet(ser)
    return json.loads(payload.decode("utf-8"))


def jpeg_frame(img):
    q = 90
    while True:
        out = io.BytesIO()
        img.save(out, "JPEG", quality=q)
        data = out.getvalue()
        if len(data) <= MAX_JPEG or q <= 10:
            break
        q -= 5
    framed = len(data).to_bytes(4, "little") + data
    return framed + (sum(framed) & 0xFFFF).to_bytes(2, "little")


def font(size):
    for name in ("segoeuib.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def render(w, h, t, info):
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    # fundo em degradê que se move
    for x in range(0, w, 4):
        c = int(60 + 60 * ((x / w + t * 0.2) % 1))
        d.rectangle([x, 0, x + 3, h], fill=(10, c // 2, c))
    d.text((40, 60), "WaterCooler OK", font=font(80), fill=(255, 255, 255))
    d.text((44, 170), f"{info.get('model')}  fw {info.get('version')}", font=font(28), fill=(180, 220, 255))
    d.text((44, 220), time.strftime("%H:%M:%S"), font=font(60), fill=(120, 255, 160))
    # barra que anda para mostrar que o quadro está atualizando
    bx = int((t * 200) % (w - 120))
    d.rounded_rectangle([bx, h - 80, bx + 120, h - 40], radius=12, fill=(255, 140, 40))
    return img


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "info"
    ser = open_display()
    try:
        info = get_info(ser)
        print("Info:", json.dumps(info, ensure_ascii=False))
        if mode != "anim":
            return
        data = info.get("data", info)
        w, h = int(data["width"]), int(data["height"])
        secs = float(sys.argv[2]) if len(sys.argv) > 2 else 15
        # mesma sequência do app oficial (main.log): setMotionTimeout [0,3], brilho, ao vivo
        ser.write(packet(0x15, [0, 3]))
        ser.flush()
        try:
            k, p = read_packet(ser, 2)
            print(f"Resposta 0x15: key={k:#x} {p!r}")
        except TimeoutError as e:
            print("0x15 sem resposta:", e)
        ser.write(packet(0x03, [100]))
        ser.flush()
        time.sleep(0.1)
        ser.write(packet(0x11))  # entrar em modo ao vivo
        ser.flush()
        # esperar o display confirmar o modo ao vivo antes de mandar quadros
        try:
            k, p = read_packet(ser, 2)
            print(f"Resposta 0x11: key={k:#x} {p!r}")
        except TimeoutError as e:
            print("0x11 sem resposta:", e)
        time.sleep(0.3)
        start = last_keep = time.time()
        frames = 0
        while (now := time.time()) - start < secs:
            if now - last_keep > 1.5:
                ser.write(packet(0x11))
                last_keep = now
            ser.write(jpeg_frame(render(w, h, now - start, data)))
            ser.flush()
            ser.read(ser.in_waiting or 0)  # descartar confirmações (keep-alive etc.)
            frames += 1
            time.sleep(max(0, 1 / 20 - (time.time() - now)))
        print(f"{frames} quadros em {secs:.0f}s ({frames / secs:.1f} fps)")
    finally:
        ser.write(b"\xff\xd9\xff\xd9")  # parar modo ao vivo
        ser.flush()
        ser.close()
        print("Porta fechada")


if __name__ == "__main__":
    main()
