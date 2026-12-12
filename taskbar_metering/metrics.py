"""
Hardware metric collectors.

  CPU / RAM usage     psutil
  GPU usage / temp    NVML (NVIDIA only, optional)
  Disk activity       Windows PhysicalDisk performance counters
  Temperatures        HWiNFO shared memory (see hwinfo.py)
"""

import json
import logging
import os
import re
import subprocess
import threading
import time

import psutil

from . import hwinfo

logger = logging.getLogger(__name__)

# The first cpu_percent() call only sets the baseline and returns 0.0.
psutil.cpu_percent(interval=None)


# --------------------------------------------------------------------------- CPU / RAM

def cpu_usage():
    try:
        return psutil.cpu_percent(interval=None)
    except Exception:
        return None


def ram_usage():
    try:
        return psutil.virtual_memory().percent
    except Exception:
        return None


# --------------------------------------------------------------------------- GPU (NVML)

_nvml = None          # the pynvml module once initialised, False when unavailable
_gpu_handle = None


def _init_nvml():
    global _nvml, _gpu_handle
    try:
        import pynvml

        pynvml.nvmlInit()
        _gpu_handle = pynvml.nvmlDeviceGetHandleByIndex(0) if pynvml.nvmlDeviceGetCount() else None
        _nvml = pynvml
    except Exception:
        _nvml = False


def gpu_metrics():
    """(usage %, temperature °C) of the first NVIDIA GPU, or (None, None)."""
    if _nvml is None:
        _init_nvml()
    if not _nvml or _gpu_handle is None:
        return None, None
    try:
        util = _nvml.nvmlDeviceGetUtilizationRates(_gpu_handle)
        temp = _nvml.nvmlDeviceGetTemperature(_gpu_handle, _nvml.NVML_TEMPERATURE_GPU)
        return util.gpu, temp
    except Exception:
        return None, None


# --------------------------------------------------------------------------- Disk activity

class _DiskActivityProbe:
    """
    Streams per-physical-disk busy time from one long-lived hidden PowerShell process
    (it exits by itself when this process dies). Never blocks the caller: latest()
    returns whatever has been read so far.
    """

    RESTART_BACKOFF = 30.0

    def __init__(self):
        self._disks = []
        self._thread = None
        self._proc = None
        self._started_at = None
        self._stopped = False

    def latest(self):
        """[{"device": "0 C:", "percent": 3.2}, ...] - device is the perf-counter instance name."""
        self._ensure_running()
        return self._disks

    def _ensure_running(self):
        if os.name != "nt" or self._stopped:
            return
        if self._thread is not None and self._thread.is_alive():
            return
        now = time.monotonic()
        if self._started_at is not None and now - self._started_at < self.RESTART_BACKOFF:
            return
        self._started_at = now
        self._thread = threading.Thread(target=self._run, name="disk-activity", daemon=True)
        self._thread.start()

    def _run(self):
        script = (
            f"$parentPid = {os.getpid()}; "
            "while (Get-Process -Id $parentPid -ErrorAction SilentlyContinue) { "
            "Get-CimInstance Win32_PerfFormattedData_PerfDisk_PhysicalDisk | "
            "Select-Object Name, PercentIdleTime | ConvertTo-Json -Compress; "
            "Start-Sleep -Seconds 2 }"
        )
        try:
            self._proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            for line in self._proc.stdout:
                disks = self._parse_line(line)
                if disks:
                    self._disks = disks
        except Exception:
            logger.warning("Disk activity probe failed", exc_info=True)
        finally:
            self._disks = [dict(d, percent=None) for d in self._disks]

    @staticmethod
    def _parse_line(line):
        line = line.strip()
        if not line:
            return None
        try:
            data = json.loads(line)
        except ValueError:
            return None
        if isinstance(data, dict):
            data = [data]
        disks = []
        for item in data:
            name = item.get("Name", "")
            if not name or name == "_Total":
                continue
            try:
                busy = 100.0 - float(item.get("PercentIdleTime", 100))
            except (TypeError, ValueError):
                continue
            disks.append({"device": name, "percent": round(max(0.0, min(100.0, busy)), 1)})
        return disks

    def stop(self):
        self._stopped = True
        if self._proc is not None:
            try:
                self._proc.kill()
            except Exception:
                pass


_disk_probe = _DiskActivityProbe()


# --------------------------------------------------------------------------- Temperatures

def _temperature(reading):
    """Reading value in °C, or None if the reading is not a plausible temperature."""
    unit = reading["unit"].upper()
    if reading["type"] != hwinfo.SENSOR_TYPE_TEMP and unit not in ("C", "°C", "F", "°F"):
        return None
    value = reading["value"]
    if unit.endswith("F"):
        value = (value - 32.0) * 5.0 / 9.0
    if not 0.0 < value < 150.0:
        return None
    return round(value, 1)


def _score_cpu_temp(label, sensor):
    name = f"{sensor} {label}"
    if "asus" in sensor and "cpu (peci)" in label:
        return 320
    if "cpu (peci calibrated)" in name:
        return 300
    if "cpu (peci)" in name or name.endswith("peci"):
        return 290
    if "tctl" in name or "tdie" in name:
        return 250
    if "tsi0" in name and "cpu" in name:
        return 280
    if "cpu package" in name:
        return 260
    if "cpu die (average)" in name:
        return 240
    if label == "cpu":
        return 180
    if "cpu" in name:
        return 170
    return -1


def cpu_temp(readings):
    best = None
    for r in readings:
        score = _score_cpu_temp(r["label"].lower(), r["sensor"].lower())
        if score < 0 or (best is not None and score <= best[0]):
            continue
        temp = _temperature(r)
        if temp is not None:
            best = (score, temp)
    return best[1] if best else None


def _score_disk_temp(label):
    if "drive temperature 2" in label:
        return 110
    if "drive temperature" in label:
        return 100
    if "temperature 2" in label:
        return 90
    return 80


def drive_temp(readings, device):
    """Temperature of a physical disk; `device` is a perf-counter name such as '0 C: D:'."""
    device = str(device).strip().upper()
    letters = set(re.findall(r"\b([A-Z]):", device))
    number = re.match(r"\d+", device)
    disk_tag = f"DISK {number.group(0)}" if number else None

    best = None
    for r in readings:
        text = f"{r['sensor']} {r['label']}".upper()
        matched = any(f"[{letter}:" in text or f" {letter}:" in text for letter in letters)
        if not matched and not (disk_tag and disk_tag in text):
            continue
        temp = _temperature(r)
        if temp is None:
            continue
        score = _score_disk_temp(r["label"].lower())
        if best is None or score > best[0]:
            best = (score, temp)
    return best[1] if best else None


def ram_temperatures(readings):
    """[{"label": "DIMM #1", "temp": 41.0}, ...] ordered by DIMM number."""
    dimms = {}
    for r in readings:
        name = f"{r['sensor']} {r['label']}".lower()
        if "gpu" in name:
            continue  # GPU memory junction temperature is not a DIMM
        if not any(word in name for word in ("dimm", "ddr", "dram", "memory")):
            continue
        temp = _temperature(r)
        if temp is None:
            continue
        match = re.search(r"dimm\s*#?\s*(\d+)", name)
        if match:
            index = int(match.group(1))
            dimms[index] = {"label": f"DIMM #{index}", "temp": temp}
        else:
            # Memory sensor without a DIMM number: keep the first one only.
            dimms.setdefault(999, {"label": r["label"] or r["sensor"] or "RAM", "temp": temp})
    return [dimms[k] for k in sorted(dimms)]


# --------------------------------------------------------------------------- Public API

def snapshot():
    """One sample of every metric. Cheap enough to call from the UI thread."""
    readings = hwinfo.read_sensors()
    gpu_usage, gpu_temp = gpu_metrics()
    return {
        "cpu_usage": cpu_usage(),
        "cpu_temp": cpu_temp(readings),
        "ram_usage": ram_usage(),
        "gpu_usage": gpu_usage,
        "gpu_temp": gpu_temp,
        "disks": [
            {"device": d["device"], "percent": d["percent"], "temp": drive_temp(readings, d["device"])}
            for d in _disk_probe.latest()
        ],
        "ram_temps": ram_temperatures(readings),
    }


def cleanup():
    global _nvml
    _disk_probe.stop()
    if _nvml:
        try:
            _nvml.nvmlShutdown()
        except Exception:
            pass
    _nvml = False
