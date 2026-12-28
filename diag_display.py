"""Diagnóstico: pisca o brilho e registra tudo o que o display responde durante o envio de quadros."""
import time

from teste_display import open_display, get_info, packet, jpeg_frame, render, read_packet


def drain(ser, tag, seen):
    data = ser.read(ser.in_waiting or 0)
    if data:
        seen.append((tag, data))


def main():
    ser = open_display()
    seen = []
    try:
        info = get_info(ser)["data"]
        print("Info ok:", info["model"], info["width"], "x", info["height"])

        ser.write(packet(0x15, [0, 3])); ser.flush()
        print("0x15 ->", read_packet(ser, 2))

        print("Piscando brilho 3x...")
        for _ in range(3):
            ser.write(packet(0x03, [0])); ser.flush(); time.sleep(0.7)
            ser.write(packet(0x03, [100])); ser.flush(); time.sleep(0.7)
            drain(ser, "brilho", seen)

        ser.write(packet(0x11)); ser.flush()
        time.sleep(0.5)
        drain(ser, "apos 0x11", seen)

        w, h = info["width"], info["height"]
        start = last = time.time()
        n = 0
        while (now := time.time()) - start < 15:
            if now - last > 1.5:
                ser.write(packet(0x11)); last = now
            ser.write(jpeg_frame(render(w, h, now - start, info))); ser.flush()
            n += 1
            drain(ser, f"quadro {n}", seen)
            time.sleep(0.05)
        time.sleep(0.5)
        drain(ser, "fim", seen)
        print(f"{n} quadros enviados")
    finally:
        ser.write(b"\xff\xd9\xff\xd9"); ser.flush(); ser.close()

    print(f"{len(seen)} trechos recebidos do display:")
    for tag, data in seen[:40]:
        print(f"  [{tag}] {data.hex()}  {data!r}"[:300])


if __name__ == "__main__":
    main()
