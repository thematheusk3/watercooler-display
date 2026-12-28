"""Coleta de métricas do sistema em segundo plano."""
import json
import re
import sys
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path

import psutil

try:
    import pynvml
except ImportError:  # pragma: no cover
    pynvml = None

LINUX = sys.platform.startswith("linux")
HISTORY = 90  # amostras (1 por segundo)


def _num(text):
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(text or ""))
    return float(m.group().replace(",", ".")) if m else None


class LibreHardwareMonitor:
    """Lê temperatura/consumo da CPU do servidor web do LibreHardwareMonitor (opcional)."""

    def __init__(self, url="http://localhost:8085/data.json"):
        self.url = url
        self._next_try = 0.0

    def read(self):
        if time.time() < self._next_try:
            return {}
        try:
            with urllib.request.urlopen(self.url, timeout=0.5) as r:
                tree = json.load(r)
        except Exception:
            self._next_try = time.time() + 15  # não insiste se não estiver rodando
            return {}
        out = {}
        temps, powers, clocks = {}, {}, []

        def walk(node):
            sid = node.get("SensorId", "") or ""
            if sid.startswith(("/amdcpu", "/intelcpu")):
                kind, text = node.get("Type"), node.get("Text", "")
                val = _num(node.get("Value"))
                if val is not None:
                    if kind == "Temperature":
                        temps[text] = val
                    elif kind == "Power":
                        powers[text] = val
                    elif kind == "Clock" and text.startswith("Core #"):
                        clocks.append(val)
            for child in node.get("Children", []):
                walk(child)

        walk(tree)
        for name in ("Core (Tctl/Tdie)", "CPU Package", "Core (Tctl)", "Tctl/Tdie"):
            if name in temps:
                out["cpu_temp"] = temps[name]
                break
        else:
            if temps:
                out["cpu_temp"] = max(temps.values())
        for name in ("Package", "CPU Package"):
            if name in powers:
                out["cpu_power"] = powers[name]
                break
        if clocks:
            out["cpu_clock"] = max(clocks)
        return out


class Nvidia:
    def __init__(self):
        self.handle = None
        self.name = None
        if pynvml is None:
            return
        try:
            pynvml.nvmlInit()
            self.handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            name = pynvml.nvmlDeviceGetName(self.handle)
            self.name = name.decode() if isinstance(name, bytes) else name
        except Exception:
            self.handle = None

    def read(self):
        if not self.handle:
            return {}
        h, out = self.handle, {}
        calls = {
            "gpu_temp": lambda: pynvml.nvmlDeviceGetTemperature(h, pynvml.NVML_TEMPERATURE_GPU),
            "gpu_util": lambda: pynvml.nvmlDeviceGetUtilizationRates(h).gpu,
            "gpu_power": lambda: pynvml.nvmlDeviceGetPowerUsage(h) / 1000,
            "gpu_fan": lambda: pynvml.nvmlDeviceGetFanSpeed(h),
            "gpu_clock": lambda: pynvml.nvmlDeviceGetClockInfo(h, pynvml.NVML_CLOCK_GRAPHICS),
        }
        for k, fn in calls.items():
            try:
                out[k] = fn()
            except Exception:
                pass
        try:
            mem = pynvml.nvmlDeviceGetMemoryInfo(h)
            out["vram_used"], out["vram_total"] = mem.used, mem.total
        except Exception:
            pass
        return out


def _linux_cpu_temp():
    """Temperatura do pacote via hwmon (Tctl no Ryzen, Package no Intel)."""
    try:
        temps = psutil.sensors_temperatures()
    except (AttributeError, OSError):
        return None
    for chip in ("k10temp", "zenpower", "coretemp"):
        rows = temps.get(chip) or []
        best = next((r for r in rows if any(x in (r.label or "").lower() for x in ("tctl", "tdie", "package"))), None)
        if best or rows:
            return (best or rows[0]).current
    return None


class Rapl:
    """Consumo da CPU pelo contador de energia do kernel (precisa de linux/liberar-consumo.sh)."""

    def __init__(self, path="/sys/class/powercap/intel-rapl:0"):
        self.path = Path(path)
        self._last = None

    def read(self):
        """Watts médios desde a última leitura, ou None sem permissão ou na primeira leitura."""
        try:
            now, energy = time.monotonic(), int((self.path / "energy_uj").read_text())
            last, self._last = self._last, (now, energy)
            if not last or now <= last[0]:
                return None
            used = energy - last[1]
            if used < 0:  # o contador deu a volta
                used += int((self.path / "max_energy_range_uj").read_text())
            return used / 1e6 / (now - last[0])
        except (OSError, ValueError):
            self._last = None
            return None


def _cpu_name():
    if LINUX:
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                return next(ln.split(":", 1)[1].strip() for ln in f if ln.startswith("model name"))
        except (OSError, StopIteration):
            return "CPU"
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
    except Exception:
        return "CPU"


def short_name(name):
    name = re.sub(r"\(R\)|\(TM\)|\bCPU\b|Processor|AMD|Intel|NVIDIA|GeForce|\d+-Core", "", name or "", flags=re.I)
    return re.sub(r"\s+", " ", name).strip()


class Sensors:
    """Amostra as métricas 1x por segundo numa thread; `snapshot()` devolve uma cópia."""

    def __init__(self):
        self.lhm = LibreHardwareMonitor()
        self.nv = Nvidia()
        self.rapl = Rapl()
        self.cpu_name = short_name(_cpu_name())
        self.gpu_name = short_name(self.nv.name or "GPU")
        self.history = {k: deque(maxlen=HISTORY) for k in ("cpu_util", "gpu_util", "net_down", "net_up")}
        self._data = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._net = psutil.net_io_counters()
        self._net_t = time.time()
        psutil.cpu_percent()
        self._thread = threading.Thread(target=self._run, daemon=True, name="sensors")

    def start(self):
        self.sample()
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.wait(1.0):
            try:
                self.sample()
            except Exception:
                pass

    def sample(self):
        d = {"cpu_util": psutil.cpu_percent()}
        vm = psutil.virtual_memory()
        d["ram_used"], d["ram_total"] = vm.used, vm.total
        net, now = psutil.net_io_counters(), time.time()
        dt = max(0.001, now - self._net_t)
        d["net_down"] = (net.bytes_recv - self._net.bytes_recv) / dt
        d["net_up"] = (net.bytes_sent - self._net.bytes_sent) / dt
        self._net, self._net_t = net, now
        d.update(self.nv.read())
        if LINUX:
            d["cpu_temp"] = _linux_cpu_temp()
            d["cpu_power"] = self.rapl.read()
            clocks = psutil.cpu_freq(percpu=True) or []
            if clocks:
                d["cpu_clock"] = max(c.current for c in clocks)
        else:
            d.update(self.lhm.read())
        d["uptime"] = now - psutil.boot_time()
        with self._lock:
            self._data = d
            for k, q in self.history.items():
                q.append(d.get(k, 0) or 0)

    def snapshot(self):
        with self._lock:
            d = dict(self._data)
            d["history"] = {k: list(q) for k, q in self.history.items()}
        d["cpu_name"], d["gpu_name"] = self.cpu_name, self.gpu_name
        return d
